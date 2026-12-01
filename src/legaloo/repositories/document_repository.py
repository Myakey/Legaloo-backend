"""pgvector similarity search over the `documents` table."""

from collections.abc import Sequence

from sqlalchemy import Float, delete, insert, select

from ..core.config import get_settings
from ..db import session as db
from ..db.models import Document
from ..schemas.document import Chunk


async def search_similar(
    embedding: list[float], limit: int | None = None, min_score: float | None = None
) -> list[Chunk]:
    """Top-k chunks by cosine similarity, minus those scoring below `min_score`.

    The cutoff is applied after the ORDER BY ... LIMIT so the HNSW index is used;
    an off-topic question comes back empty instead of with k unrelated chunks.
    """
    s = get_settings()
    top_k = limit if limit is not None else s.top_k
    cutoff = min_score if min_score is not None else s.min_score
    # Cosine distance; the operand is cast to vector(768) by the Vector type.
    distance = Document.embedding.op("<=>", return_type=Float)(embedding)
    stmt = (
        select(
            Document.id,
            Document.content,
            Document.source,
            (1 - distance).label("score"),
        )
        .order_by(distance)
        .limit(top_k)
    )
    async with db.use(None) as s:
        rows = (await s.execute(stmt)).all()
    return [
        Chunk(id=str(r.id), content=r.content, source=r.source, score=float(r.score))
        for r in rows
        if float(r.score) >= cutoff
    ]


async def replace_sources(
    sources: Sequence[str], rows: Sequence[tuple[str, str, list[float]]]
) -> int:
    """Delete every row whose source is in `sources`, then insert
    (content, source, embedding) rows, in one transaction. Returns rows deleted."""
    async with db.transaction() as s:
        deleted = await s.execute(delete(Document).where(Document.source.in_(sources)))
        if rows:
            await s.execute(
                insert(Document),
                [{"content": c, "source": src, "embedding": e} for c, src, e in rows],
            )
    return deleted.rowcount or 0
