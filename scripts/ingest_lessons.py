"""Demo chat corpus: embed every READ-step paragraph into `documents`.

Run locally, never on Vercel:

    uv run --group ingest python scripts/ingest_lessons.py

Each paragraph of an active course becomes one row with `source` = the level
title. Re-running is safe: rows whose source is any level title (archived
courses included, so the old curriculum leaves the corpus) are deleted first,
in the same transaction as the inserts.
"""

import asyncio

import httpx

from legaloo.core.config import get_settings
from legaloo.repositories.document_repository import replace_sources
from legaloo.repositories.lesson_repository import (
    list_level_titles,
    list_read_paragraphs,
)
from legaloo.services.embedding_service import embed_document

_CONCURRENCY = 2
_RETRIES = 8  # the free tier answers 429 when embedding ~170 paragraphs at once


async def main() -> None:
    s = get_settings()
    if not s.database_url or not s.gemini_api_key:
        raise SystemExit("DATABASE_URL and GEMINI_API_KEY must be set (see .env)")

    paragraphs = await list_read_paragraphs()
    print(f"found {len(paragraphs)} READ paragraphs")

    sem = asyncio.Semaphore(_CONCURRENCY)

    async def embed_one(text: str) -> list[float]:
        async with sem:
            for attempt in range(_RETRIES):
                try:
                    return await embed_document(text)
                except httpx.HTTPStatusError as e:
                    if e.response.status_code != 429 or attempt == _RETRIES - 1:
                        raise
                    await asyncio.sleep(min(60, 2**attempt * 2))
            raise AssertionError("unreachable")

    embeddings = await asyncio.gather(*(embed_one(p) for _, p in paragraphs))
    sources = sorted({title for title, _ in paragraphs})

    deleted = await replace_sources(
        sorted(set(sources) | set(await list_level_titles())),
        [
            (text, title, emb)
            for (title, text), emb in zip(paragraphs, embeddings, strict=True)
        ],
    )
    print(f"{deleted} old rows removed")
    print(f"inserted {len(paragraphs)} rows from {len(sources)} levels")


if __name__ == "__main__":
    asyncio.run(main())
