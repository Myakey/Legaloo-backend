"""Streaming generation. Yields text chunks so the client can start TTS early.

Free-tier models get overloaded (503) or retired (404) without notice, so each
configured model is tried in turn until one starts streaming. Once text has
been yielded we never switch models: the client already has half an answer.
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ..core.config import get_settings
from ..core.http import client

log = logging.getLogger(__name__)

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"

# Per attempt. `read` is the gap allowed between streamed chunks, so a stuck model
# fails fast enough to leave time for a fallback inside Vercel's 60s limit.
_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
# Whole-answer JSON calls: three models x 15 s still fits in Vercel's 60 s.
_JSON_TIMEOUT = httpx.Timeout(15.0, connect=5.0)


async def _stream_model(model: str, prompt: str) -> AsyncIterator[str]:
    s = get_settings()
    url = f"{_ENDPOINT}/{model}:streamGenerateContent?alt=sse"
    async with client().stream(
        "POST",
        url,
        headers={"x-goog-api-key": s.gemini_api_key},
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=_TIMEOUT,
    ) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            payload = line.removeprefix("data: ").strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                data = json.loads(payload)
                yield data["candidates"][0]["content"]["parts"][0]["text"]
            except (json.JSONDecodeError, KeyError, IndexError):
                continue


async def stream_completion(prompt: str) -> AsyncIterator[str]:
    models = get_settings().llm_models
    for i, model in enumerate(models):
        started = False
        try:
            async for piece in _stream_model(model, prompt):
                started = True
                yield piece
            return
        except httpx.HTTPError as e:
            if started or i == len(models) - 1:
                raise
            log.warning("model %s failed (%s); trying %s", model, e, models[i + 1])


class LLMError(Exception):
    """Every configured model failed, or returned something that isn't the JSON asked for."""


async def _generate_json_model(
    model: str, prompt: str, schema: dict[str, Any]
) -> dict[str, Any]:
    s = get_settings()
    resp = await client().post(
        f"{_ENDPOINT}/{model}:generateContent",
        headers={"x-goog-api-key": s.gemini_api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        },
        timeout=_JSON_TIMEOUT,
    )
    resp.raise_for_status()
    try:
        parts = resp.json()["candidates"][0]["content"]["parts"]
        raw = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        data = json.loads(raw)
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMError(f"{model}: unparseable response") from e
    if not isinstance(data, dict):
        raise LLMError(f"{model}: expected a JSON object")
    return data


async def generate_json(prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
    """One structured (JSON) answer, not streamed. Used to grade Judge reasoning.

    Tries each configured model in turn, like stream_completion. Raises LLMError
    when all of them fail, so the caller can fall back (and not charge a token).
    """
    models = get_settings().llm_models
    for model in models:
        try:
            return await _generate_json_model(model, prompt, schema)
        except (httpx.HTTPError, LLMError) as e:
            log.warning("model %s failed for JSON (%s)", model, e)
    raise LLMError("all models failed")
