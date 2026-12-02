"""Voice mode safety net: turn any digits the model still writes into Indonesian words.

The prompt already asks for numbers as words, but small models slip, most often on
hotline numbers ("SAPA 129"), exactly where on-device TTS must read clearly. This
runs on the streamed text, so a number split across two pieces is held back until
it is complete.
"""

import re
from collections.abc import AsyncIterator

_ONES = [
    "nol", "satu", "dua", "tiga", "empat", "lima",
    "enam", "tujuh", "delapan", "sembilan",
]  # fmt: skip
_SCALES = [(10**12, "triliun"), (10**9, "miliar"), (10**6, "juta"), (1000, "ribu")]

# 250.000 / 1.500.000 (Indonesian thousands separators) or a plain digit run.
_NUMBER = re.compile(r"\d{1,3}(?:\.\d{3})+(?!\d)|\d+")
# Hotlines and other short service numbers are read digit by digit.
_SPOKEN_AS_DIGITS = {"112", "110", "113", "118", "119", "129", "131", "148"}


def _below_1000(n: int) -> str:
    words = []
    hundreds, rest = divmod(n, 100)
    if hundreds:
        words.append("seratus" if hundreds == 1 else f"{_ONES[hundreds]} ratus")
    if rest >= 20:
        tens, ones = divmod(rest, 10)
        words.append(f"{_ONES[tens]} puluh")
        if ones:
            words.append(_ONES[ones])
    elif rest >= 12:
        words.append(f"{_ONES[rest - 10]} belas")
    elif rest == 11:
        words.append("sebelas")
    elif rest == 10:
        words.append("sepuluh")
    elif rest:
        words.append(_ONES[rest])
    return " ".join(words)


def number_to_words(n: int) -> str:
    if n == 0:
        return "nol"
    words = []
    for value, name in _SCALES:
        count, n = divmod(n, value)
        if count:
            words.append(
                "seribu"
                if value == 1000 and count == 1
                else f"{number_to_words(count)} {name}"
            )
    if n:
        words.append(_below_1000(n))
    return " ".join(words)


def _spell(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = raw.replace(".", "")
    # Phone-like (leading zero, long runs) and hotlines: digit by digit.
    if (
        raw in _SPOKEN_AS_DIGITS
        or (digits.startswith("0") and len(digits) > 1)
        or len(digits) > 13
    ):
        return " ".join(_ONES[int(d)] for d in digits)
    return number_to_words(int(digits))


def spell_numbers(text: str) -> str:
    return _NUMBER.sub(_spell, text)


async def spell_numbers_stream(pieces: AsyncIterator[str]) -> AsyncIterator[str]:
    pending = ""
    async for piece in pieces:
        text = pending + piece
        # Hold back a trailing number (and a trailing "." that may join "250.000").
        m = re.search(r"[\d.]*\d\.?$", text)
        cut = m.start() if m else len(text)
        pending = text[cut:]
        if text[:cut]:
            yield spell_numbers(text[:cut])
    if pending:
        yield spell_numbers(pending)
