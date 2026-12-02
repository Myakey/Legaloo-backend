"""RAG chat orchestration: embed -> retrieve -> build prompt -> stream answer.

The stream must never be empty and must not die with a traceback mid-response:
once the 200 is sent the client can't see an error status, so failures are
turned into a short Indonesian message in the stream itself.
"""

import logging
from collections.abc import AsyncIterator

from ..repositories import document_repository
from ..schemas.chat import ChatRequest
from ..schemas.document import Chunk
from . import embedding_service, llm_service
from .prompt_service import NOT_AN_ANSWER, build_prompt
from .speech_text import spell_numbers_stream

log = logging.getLogger(__name__)

GENERAL_NOTE_TEXT = (
    "Catatan: Legaloo belum punya sumber hukum untuk pertanyaan ini, "
    "jadi ini informasi umum ya.\n\n"
)
GENERAL_NOTE_VOICE = "Ini informasi umum ya. "
FALLBACK_ANSWER = (
    "Maaf, Legaloo belum bisa menjawab sekarang. Coba lagi sebentar lagi ya."
)
# The model's stream broke after some text was already sent: say so instead of
# leaving a half sentence that looks like a complete answer.
CUT_OFF_NOTE = "\n\nMaaf, jawabannya terputus. Coba tanya lagi ya."


async def _retrieve(query: str) -> list[Chunk]:
    # Retrieval failing (DB down, embedding error) degrades to a general answer.
    try:
        embedding = await embedding_service.embed_query(query)
        return await document_repository.search_similar(embedding)
    except Exception:
        log.exception("retrieval failed; answering without context")
        return []


async def _general(pieces: AsyncIterator[str], note: str) -> AsyncIterator[str]:
    """Answers without lesson context get the "informasi umum" note, unless the
    model opens with NOT_AN_ANSWER (a refusal, redirect or comfort message, where
    "this is general info" would read oddly). Only the first few characters are
    held back to look for the marker, so the answer still streams.
    """
    buf = ""
    async for piece in pieces:
        if buf is None:
            yield piece
            continue
        buf += piece
        head = buf.lstrip()
        if NOT_AN_ANSWER.startswith(head):
            continue  # could still become the marker: wait for more
        if head.startswith(NOT_AN_ANSWER):
            rest = head[len(NOT_AN_ANSWER) :].lstrip()
        else:
            rest = note + buf
        buf = None
        if rest:
            yield rest
    if buf and buf.strip() and not NOT_AN_ANSWER.startswith(buf.strip()):
        yield note + buf  # stream ended while still a possible marker prefix


async def answer(req: ChatRequest) -> AsyncIterator[str]:
    query = req.query.strip()
    chunks = await _retrieve(query)
    prompt = build_prompt(query, chunks, req.voice_mode)

    stream = llm_service.stream_completion(prompt)
    if not chunks:
        note = GENERAL_NOTE_VOICE if req.voice_mode else GENERAL_NOTE_TEXT
        stream = _general(stream, note)
    if req.voice_mode:
        # TTS needs words, and the model sometimes writes "SAPA 129" anyway.
        stream = spell_numbers_stream(stream)

    produced = False
    try:
        async for piece in stream:
            if piece:
                produced = True
                yield piece
    except Exception:
        log.exception("generation failed")
        if produced:
            yield CUT_OFF_NOTE
    if not produced:
        yield FALLBACK_ANSWER
