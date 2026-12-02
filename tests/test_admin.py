"""Admin API: role checks, content validation and request wiring.

The renumbering SQL itself is exercised by scripts/smoke_admin.py against a real
Postgres; here the repository is replaced with recorders.
"""

from typing import Any

import pytest
from conftest import BUDI_HASH, FakeDB
from fastapi.testclient import TestClient

from legaloo.core.errors import AppError
from legaloo.repositories import admin_repository
from legaloo.repositories.admin_repository import CourseRow, LevelRow, StepData
from legaloo.repositories.user_repository import UserRow
from legaloo.schemas.admin import StepIn
from legaloo.services import admin_service

ADMIN_ID = "22222222-2222-4222-8222-222222222222"


def quiz(correct: int = 0, n: int = 4) -> dict[str, Any]:
    return {
        "kind": "QUIZ",
        "mascotMessage": "Pilih jawabanmu!",
        "content": {
            "question": "Apa?",
            "options": [
                {"text": f"Opsi {i}", "correct": i == correct} for i in range(n)
            ],
            "feedbackCorrect": "Benar!",
            "feedbackWrong": "Kurang tepat.",
        },
    }


READ = {"kind": "READ", "title": "Judul", "content": {"paragraphs": ["Satu.", "Dua."]}}


@pytest.fixture
def admin_auth(client: TestClient, fake_db: FakeDB) -> dict[str, str]:
    fake_db.users[ADMIN_ID] = UserRow(
        ADMIN_ID, "Admin", "admin@legaloo.id", BUDI_HASH, 10, "ADMIN"
    )
    r = client.post(
        "/auth/login", json={"email": "admin@legaloo.id", "password": "legaloo123"}
    )
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """One course with two lessons; mutations are recorded instead of run."""
    calls: dict[str, Any] = {}
    course = CourseRow(
        1, 1, "Hak", 1, "KURSUS 1, UNIT 1",
        [LevelRow(1, "LESSON", "L1", 2), LevelRow(2, "LESSON", "L2", 2)],
    )  # fmt: skip
    steps = [
        StepData("READ", "MODE BACA", None, None, {"paragraphs": ["a"]}),
        StepData("QUIZ", "MODE KUIS", None, None, quiz()["content"]),
    ]

    async def lock_course(s: Any, cid: int) -> bool:
        return cid == 1

    async def get_course(cid: int, s: Any = None) -> CourseRow | None:
        return course if cid == 1 else None

    async def get_steps(cid: int, pos: int, s: Any = None) -> list[StepData]:
        return calls.get("steps", steps)

    async def create_level(
        s: Any, cid: int, pos: int, t: str, title: str, st: Any, uk: Any = None
    ) -> None:
        calls["create"] = (cid, pos, t, title)
        calls["steps"] = st
        course.levels.insert(pos - 1, LevelRow(pos, t, title, len(st)))

    async def reorder_levels(s: Any, cid: int, ordered: list[int]) -> None:
        calls["reorder"] = ordered

    for f in (lock_course, get_course, get_steps, create_level, reorder_levels):
        monkeypatch.setattr(admin_repository, f.__name__, f)
    return calls


# ------------------------------------------------------------------------- auth


def test_admin_requires_admin_role(
    client: TestClient, auth: dict[str, str], admin_auth: dict[str, str]
) -> None:
    assert client.get("/admin/meta").status_code == 401
    r = client.get("/admin/meta", headers=auth)  # Budi is a LEARNER
    assert r.status_code == 403
    assert r.json() == {"detail": "Halaman ini khusus admin", "field": None}
    r = client.get("/admin/meta", headers=admin_auth)
    assert r.status_code == 200
    meta = r.json()
    assert meta["stepKinds"] == [
        "READ", "EXAMPLES", "QUIZ", "SPOT", "IMAGE", "CASE", "DRAG"
    ]  # fmt: skip
    assert {i["key"] for i in meta["illustrations"]} == {
        "CROSSING_GREEN",
        "CROSSING_RED_CAR",
    }


def test_me_reports_role(client: TestClient, admin_auth: dict[str, str]) -> None:
    assert client.get("/me", headers=admin_auth).json()["role"] == "ADMIN"


# ------------------------------------------------------------------- validation


def _err(fn: Any, *args: Any) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*args)
    assert e.value.status_code == 422
    return e.value


def test_valid_lesson_is_normalized() -> None:
    steps = admin_service.validate_steps(
        "LESSON",
        [
            StepIn(**{**READ, "content": {"paragraphs": ["  a  "], "junk": 1}}),
            StepIn(**quiz()),
        ],
    )
    assert [s.mode_label for s in steps] == ["MODE BACA", "MODE KUIS"]
    assert steps[0].content == {"paragraphs": ["a"]}  # trimmed, unknown key dropped


@pytest.mark.parametrize(
    ("step", "field", "detail"),
    [
        (
            quiz(n=3),
            "steps.0.content.options",
            "Pilihan jawaban harus berisi tepat 4 item",
        ),
        (
            quiz(correct=9),
            "steps.0.content.options",
            "Harus ada tepat 1 jawaban yang benar",
        ),
        ({"kind": "VIDEO"}, "steps.0.kind", "Jenis langkah tidak dikenal"),
        (
            {"kind": "READ", "content": {"paragraphs": ["ok", " "]}},
            "steps.0.content.paragraphs.1",
            "Paragraf wajib diisi",
        ),
        (
            {
                "kind": "EXAMPLES",
                "content": {
                    "examples": [
                        {
                            "label": "X",
                            "tone": "GOOD",
                            "caption": "c",
                            "illustration": "NOPE",
                        }
                    ]
                },
            },
            "steps.0.content.examples.0.illustration",
            "Ilustrasi tidak dikenal",
        ),
    ],
)
def test_bad_step_points_at_field(step: dict, field: str, detail: str) -> None:
    e = _err(admin_service.validate_step, StepIn(**step), "steps.0")
    assert (e.field, e.detail) == (field, detail)


@pytest.mark.parametrize(
    ("level_type", "kinds"),
    [
        ("LESSON", ["QUIZ"]),
        ("LESSON", ["READ", "QUIZ", "QUIZ"]),
        ("LESSON", ["READ", "READ", "READ", "QUIZ"]),
        ("LESSON", ["QUIZ", "READ"]),
        ("PRACTICE", ["QUIZ", "QUIZ"]),
        ("PRACTICE", ["READ", "QUIZ", "QUIZ"]),
    ],
)
def test_bad_structure(level_type: str, kinds: list[str]) -> None:
    assert _err(admin_service.check_structure, level_type, kinds).field == "steps"


def test_good_structures() -> None:
    admin_service.check_structure("LESSON", ["READ", "QUIZ"])
    admin_service.check_structure("LESSON", ["READ", "EXAMPLES", "QUIZ"])
    admin_service.check_structure("PRACTICE", ["QUIZ"] * 3)
    admin_service.check_structure("LESSON", ["READ", "SPOT"])
    admin_service.check_structure("PRACTICE", ["QUIZ", "SPOT", "QUIZ"])


def spot(**content: Any) -> StepIn:
    base = {
        "instruction": "Temukan 2 perbedaan!",
        "scene": "STREET",
        "differences": [
            {
                "spot": "RIDER_HELMET",
                "label": "Tanpa helm",
                "explanation": "Wajib helm.",
            },
            {
                "spot": "PEDESTRIAN_LIGHT",
                "label": "Lampu merah",
                "explanation": "Tunggu.",
            },
        ],
        "feedbackCorrect": "Hebat!",
        "feedbackWrong": "Coba lagi.",
    }
    return StepIn(kind="SPOT", content={**base, **content})


def test_spot_step_is_normalized() -> None:
    step = admin_service.validate_step(spot(extra="dropped"), "steps.1")
    assert step.mode_label == "MODE MAIN"
    assert step.content["maxMistakes"] == 3  # default
    assert "extra" not in step.content
    assert [d["spot"] for d in step.content["differences"]] == [
        "RIDER_HELMET",
        "PEDESTRIAN_LIGHT",
    ]


@pytest.mark.parametrize(
    ("content", "field"),
    [
        ({"scene": "MOON"}, "steps.1.content.scene"),
        ({"differences": []}, "steps.1.content.differences"),
        (
            {"differences": [{"spot": "DESK", "label": "x", "explanation": "y"}]},
            "steps.1.content.differences.0.spot",
        ),
        (
            {
                "differences": [
                    {"spot": "RIDER_HELMET", "label": "a", "explanation": "b"},
                    {"spot": "RIDER_HELMET", "label": "c", "explanation": "d"},
                ]
            },
            "steps.1.content.differences.1.spot",
        ),
        ({"maxMistakes": 9}, "steps.1.content.maxMistakes"),
        ({"maxMistakes": True}, "steps.1.content.maxMistakes"),
        ({"instruction": " "}, "steps.1.content.instruction"),
    ],
)
def test_bad_spot_points_at_field(content: dict, field: str) -> None:
    assert _err(admin_service.validate_step, spot(**content), "steps.1").field == field


def test_meta_lists_scenes(client: TestClient, admin_auth: dict[str, str]) -> None:
    meta = client.get("/admin/meta", headers=admin_auth).json()
    street = next(sc for sc in meta["scenes"] if sc["key"] == "STREET")
    assert {
        "key": "RIDER_HELMET",
        "description": street["spots"][2]["description"],
    } in street["spots"]
    assert meta["modeLabels"]["SPOT"] == "MODE MAIN"


# ------------------------------------------------------------------------ routes


def test_create_level_inserts_with_steps(
    client: TestClient, admin_auth: dict[str, str], repo: dict[str, Any]
) -> None:
    r = client.post(
        "/admin/courses/1/levels",
        headers=admin_auth,
        json={
            "type": "LESSON",
            "title": " Baru ",
            "position": 1,
            "steps": [READ, quiz()],
        },
    )
    assert r.status_code == 201, r.text
    assert repo["create"] == (1, 1, "LESSON", "Baru")
    assert [s.kind for s in repo["steps"]] == ["READ", "QUIZ"]
    body = r.json()
    assert body["position"] == 1
    assert [s["modeLabel"] for s in body["steps"]] == ["MODE BACA", "MODE KUIS"]


def test_create_level_rejects_bad_position_and_empty_steps(
    client: TestClient, admin_auth: dict[str, str], repo: dict[str, Any]
) -> None:
    url = "/admin/courses/1/levels"
    r = client.post(
        url, headers=admin_auth, json={"type": "LESSON", "title": "X", "steps": []}
    )
    assert (r.status_code, r.json()["field"]) == (422, "steps")
    body = {"type": "LESSON", "title": "X", "position": 9, "steps": [READ, quiz()]}
    r = client.post(url, headers=admin_auth, json=body)
    assert r.json() == {"detail": "Posisi harus 1-3", "field": "position"}
    assert "create" not in repo
    r = client.post(
        "/admin/courses/99/levels", headers=admin_auth, json={**body, "position": 1}
    )
    assert (r.status_code, r.json()["detail"]) == (404, "Kursus tidak ditemukan")


def test_reorder_levels_needs_every_position(
    client: TestClient, admin_auth: dict[str, str], repo: dict[str, Any]
) -> None:
    url = "/admin/courses/1/levels/order"
    r = client.put(url, headers=admin_auth, json={"positions": [2]})
    assert (r.status_code, r.json()["field"]) == (422, "positions")
    r = client.put(url, headers=admin_auth, json={"positions": [2, 1]})
    assert r.status_code == 200
    assert repo["reorder"] == [2, 1]


def test_admin_type_errors_report_dotted_field(
    client: TestClient, admin_auth: dict[str, str]
) -> None:
    r = client.put(
        "/admin/courses/1/levels/1/steps",
        headers=admin_auth,
        json={"steps": [{"kind": "READ", "content": "not an object"}]},
    )
    assert r.status_code == 422
    assert r.json() == {
        "detail": "Data yang dikirim tidak valid",
        "field": "steps.0.content",
    }


def test_replace_steps_can_switch_type(
    client: TestClient,
    admin_auth: dict[str, str],
    repo: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def update_level(s: Any, cid: int, pos: int, values: dict) -> None:
        repo["update"] = values

    async def replace_steps(s: Any, cid: int, pos: int, st: Any) -> None:
        repo["steps"] = st

    monkeypatch.setattr(admin_repository, "update_level", update_level)
    monkeypatch.setattr(admin_repository, "replace_steps", replace_steps)
    url = "/admin/courses/1/levels/1/steps"
    practice = {"steps": [quiz(), quiz(1), quiz(2)]}

    # Without `type`, 3 quizzes don't fit the LESSON level.
    r = client.put(url, headers=admin_auth, json=practice)
    assert (r.status_code, r.json()["field"]) == (422, "steps")
    assert "update" not in repo

    r = client.put(url, headers=admin_auth, json={**practice, "type": "PRACTICE"})
    assert r.status_code == 200
    assert repo["update"] == {"type": "PRACTICE", "unit_kind": None}
    assert [st.kind for st in repo["steps"]] == ["QUIZ"] * 3

    r = client.put(url, headers=admin_auth, json={**practice, "type": "GAME"})
    assert (r.status_code, r.json()["field"]) == (422, "type")


def test_admin_ui_page_is_served(client: TestClient) -> None:
    r = client.get("/admin-ui")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "Legaloo Admin" in r.text
    assert "innerHTML" not in r.text  # DOM is built with textContent only
