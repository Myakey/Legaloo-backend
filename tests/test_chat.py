"""Chat with Gemini and pgvector mocked."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from legaloo.repositories import document_repository
from legaloo.schemas.document import Chunk
from legaloo.services import chat_service, embedding_service, llm_service

CHUNK = Chunk(id="1", content="Penumpang wajib memakai helm.", source="Helm", score=0.9)


@pytest.fixture
def client(client: TestClient, auth: dict[str, str]) -> TestClient:
    """Every chat test is signed in as Budi unless it says otherwise."""
    client.headers.update(auth)
    return client


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {
        "chunks": [CHUNK],
        "pieces": ["Ya, ", "wajib."],
        "prompt": None,
    }

    async def embed_query(text: str) -> list[float]:
        return [0.0] * embedding_service.EMBEDDING_DIM

    async def search_similar(embedding: list[float], limit: int | None = None):
        return state["chunks"]

    async def stream_completion(prompt: str) -> AsyncIterator[str]:
        state["prompt"] = prompt
        for p in state["pieces"]:
            if isinstance(p, Exception):
                raise p
            yield p

    monkeypatch.setattr(embedding_service, "embed_query", embed_query)
    monkeypatch.setattr(document_repository, "search_similar", search_similar)
    monkeypatch.setattr(llm_service, "stream_completion", stream_completion)
    return state


def _ask(client: TestClient, voice: bool = False) -> str:
    r = client.post(
        "/chat",
        json={"query": "Apakah penumpang motor wajib pakai helm?", "voice_mode": voice},
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    return r.text


def test_chat_with_context(client: TestClient, gemini: dict[str, Any]) -> None:
    assert _ask(client) == "Ya, wajib."
    assert "[Helm]" in gemini["prompt"]


def test_chat_without_context_still_answers(
    client: TestClient, gemini: dict[str, Any]
) -> None:
    gemini["chunks"] = []
    assert _ask(client) == chat_service.GENERAL_NOTE_TEXT + "Ya, wajib."
    assert "tidak tahu" not in gemini["prompt"]
    assert _ask(client, voice=True).startswith(chat_service.GENERAL_NOTE_VOICE)


def test_chat_retrieval_failure_degrades(
    client: TestClient, gemini: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(text: str) -> list[float]:
        raise RuntimeError("gemini down")

    monkeypatch.setattr(embedding_service, "embed_query", broken)
    assert _ask(client) == chat_service.GENERAL_NOTE_TEXT + "Ya, wajib."


@pytest.mark.parametrize("pieces", [[], [""], [RuntimeError("boom")]])
def test_chat_never_streams_empty(
    client: TestClient, gemini: dict[str, Any], pieces: list
) -> None:
    gemini["pieces"] = pieces
    assert _ask(client) == chat_service.FALLBACK_ANSWER


def test_chat_keeps_partial_answer_on_midstream_error(
    client: TestClient, gemini: dict[str, Any]
) -> None:
    gemini["pieces"] = ["Ya, ", RuntimeError("boom")]
    assert _ask(client) == "Ya, " + chat_service.CUT_OFF_NOTE


async def test_embed_sends_768_dims(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    class FakeResponse:
        def raise_for_status(self) -> None: ...

        def json(self) -> dict:
            return {"embedding": {"values": [0.1] * 768}}

    class FakeClient:
        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            sent.update(url=url, **kwargs)
            return FakeResponse()

    monkeypatch.setattr(embedding_service, "client", lambda: FakeClient())
    for fn, task in (
        (embedding_service.embed_query, "RETRIEVAL_QUERY"),
        (embedding_service.embed_document, "RETRIEVAL_DOCUMENT"),
    ):
        assert len(await fn("helm")) == 768
        assert sent["json"]["outputDimensionality"] == 768
        assert sent["json"]["taskType"] == task


# ------------------------------------------------------------- model fallback


def _http_error(status: int) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://example.invalid")
    return httpx.HTTPStatusError(
        "x", request=req, response=httpx.Response(status, request=req)
    )


async def _collect(it: AsyncIterator[str]) -> str:
    return "".join([p async for p in it])


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Each model's behaviour: a list of pieces, where an exception is raised in place."""
    state: dict[str, Any] = {"tried": [], "plan": {}}
    monkeypatch.setenv("LLM_MODEL", "a")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "b, c")

    async def fake(model: str, prompt: str) -> AsyncIterator[str]:
        state["tried"].append(model)
        for p in state["plan"].get(model, ["ok"]):
            if isinstance(p, Exception):
                raise p
            yield p

    monkeypatch.setattr(llm_service, "_stream_model", fake)
    return state


async def test_fallback_on_overload(models: dict[str, Any]) -> None:
    models["plan"] = {"a": [_http_error(503)], "b": [_http_error(404)], "c": ["Ya."]}
    assert await _collect(llm_service.stream_completion("p")) == "Ya."
    assert models["tried"] == ["a", "b", "c"]


async def test_no_fallback_after_text_started(models: dict[str, Any]) -> None:
    models["plan"] = {"a": ["Ya, ", httpx.ReadTimeout("slow")]}
    with pytest.raises(httpx.ReadTimeout):
        await _collect(llm_service.stream_completion("p"))
    assert models["tried"] == ["a"]


async def test_last_model_error_propagates(models: dict[str, Any]) -> None:
    models["plan"] = {m: [_http_error(503)] for m in "abc"}
    with pytest.raises(httpx.HTTPStatusError):
        await _collect(llm_service.stream_completion("p"))


def test_model_list_dedupes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "x")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "y,x,,y")
    from legaloo.core.config import Settings

    assert Settings().llm_models == ["x", "y"]


# ------------------------------------------------------------ relevance cutoff


async def test_search_drops_low_scores(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    rows = [
        SimpleNamespace(id=1, content="helm", source="Helm", score=0.74),
        SimpleNamespace(id=2, content="hak", source="Hak", score=0.58),
    ]

    class FakeSession:
        async def execute(self, stmt: Any) -> Any:
            return SimpleNamespace(all=lambda: rows)

    @asynccontextmanager
    async def use(_: Any):  # type: ignore[no-untyped-def]
        yield FakeSession()

    from legaloo.db import session as db

    monkeypatch.setattr(db, "use", use)
    chunks = await document_repository.search_similar([0.0] * 768)
    assert [c.source for c in chunks] == ["Helm"]  # default MIN_SCORE 0.65
    assert (
        len(await document_repository.search_similar([0.0] * 768, min_score=0.5)) == 2
    )


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        (
            ["[LUAR] Legaloo ", "membantu belajar hukum."],
            "Legaloo membantu belajar hukum.",
        ),
        (["[LU", "AR]", "Halo!"], "Halo!"),
        ([" [LUAR]\n", "Halo!"], "Halo!"),
        (["[", "Halo"], chat_service.GENERAL_NOTE_TEXT + "[Halo"),
        (["Ya, ", "wajib."], chat_service.GENERAL_NOTE_TEXT + "Ya, wajib."),
        (["[LU"], chat_service.FALLBACK_ANSWER),  # only a marker prefix: no answer
        (["[LUAR]"], chat_service.FALLBACK_ANSWER),
    ],
)
def test_general_note_skipped_for_marked_non_answers(
    client: TestClient, gemini: dict[str, Any], pieces: list, expected: str
) -> None:
    gemini["chunks"] = []
    gemini["pieces"] = pieces
    assert _ask(client) == expected
    assert "[LUAR]" in gemini["prompt"]


def test_marker_rule_only_without_context(
    client: TestClient, gemini: dict[str, Any]
) -> None:
    _ask(client)
    assert "[LUAR]" not in gemini["prompt"]


def test_chat_requires_login(client: TestClient, gemini: dict[str, Any]) -> None:
    body = {"query": "Apakah penumpang motor wajib pakai helm?", "voice_mode": False}
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer salah"}):
        r = client.post("/chat", json=body, headers=headers)
        assert r.status_code == 401
        assert r.json() == {
            "detail": "Sesi berakhir, silakan masuk lagi",
            "field": None,
        }
    assert gemini["prompt"] is None  # no Gemini call without a login


def test_blank_query_is_rejected(client: TestClient, gemini: dict[str, Any]) -> None:
    r = client.post("/chat", json={"query": "   \n ", "voice_mode": False})
    assert r.status_code == 422
    assert gemini["prompt"] is None


def test_voice_mode_never_streams_digits(
    client: TestClient, gemini: dict[str, Any]
) -> None:
    gemini["pieces"] = ["Hubungi SAPA 1", "29 atau 112."]
    answer = _ask(client, voice=True)
    assert answer == "Hubungi SAPA satu dua sembilan atau satu satu dua."
    gemini["pieces"] = ["Umur 17 tahun."]
    assert _ask(client) == "Umur 17 tahun."  # text mode keeps digits
