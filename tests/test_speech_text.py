from collections.abc import AsyncIterator

import pytest

from legaloo.services.speech_text import (
    number_to_words,
    spell_numbers,
    spell_numbers_stream,
)


@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "nol"),
        (7, "tujuh"),
        (10, "sepuluh"),
        (11, "sebelas"),
        (17, "tujuh belas"),
        (21, "dua puluh satu"),
        (100, "seratus"),
        (250, "dua ratus lima puluh"),
        (1000, "seribu"),
        (2009, "dua ribu sembilan"),
        (250000, "dua ratus lima puluh ribu"),
        (1500000, "satu juta lima ratus ribu"),
    ],
)
def test_number_to_words(n: int, words: str) -> None:
    assert number_to_words(n) == words


def test_spell_numbers() -> None:
    assert spell_numbers("SAPA 129 atau 112.") == (
        "SAPA satu dua sembilan atau satu satu dua."
    )
    assert spell_numbers("umur 17 tahun, denda Rp250.000") == (
        "umur tujuh belas tahun, denda Rpdua ratus lima puluh ribu"
    )
    assert (
        spell_numbers("UU No. 22 Tahun 2009")
        == "UU No. dua puluh dua Tahun dua ribu sembilan"
    )
    assert spell_numbers("HP 0812") == "HP nol delapan satu dua"


async def _collect(pieces: list[str]) -> str:
    async def gen() -> AsyncIterator[str]:
        for p in pieces:
            yield p

    return "".join([p async for p in spell_numbers_stream(gen())])


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        (["SAPA 1", "29 atau 11", "2."], "SAPA satu dua sembilan atau satu satu dua."),
        (["denda 250", ".", "000 rupiah"], "denda dua ratus lima puluh ribu rupiah"),
        (["umur 17", " tahun."], "umur tujuh belas tahun."),
        (["Tanpa angka."], "Tanpa angka."),
    ],
)
async def test_stream_joins_split_numbers(pieces: list[str], expected: str) -> None:
    assert await _collect(pieces) == expected
