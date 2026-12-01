"""Prompt assembly. Keep the voice-mode rules mechanical and short."""

from ..core.config import get_settings
from ..schemas.document import Chunk

_VOICE_RULES = """\
Jawab dalam Bahasa Indonesia.
- Maksimal 2 kalimat.
- Teks biasa saja. Tanpa daftar, tanpa tanda bintang, tanpa emoji.
- Tulis angka dengan huruf.
- Kalau konteks tidak memuat jawabannya, bilang tidak tahu."""

# The app shows the answer as plain text, so markdown (**, #, -) would appear literally.
_TEXT_RULES = """\
Jawab dalam Bahasa Indonesia, berdasarkan konteks di bawah, untuk pelajar muda,
dengan bahasa sederhana dan ramah.
- Teks biasa saja. Tanpa markdown: tanpa tanda bintang, tanpa tanda pagar.
- Sebutkan nama sumbernya. Jangan menyebut kata "teks" atau "konteks".
- Kalau konteks tidak memuat jawabannya, bilang tidak tahu."""

# Shared by every rule set. The audience is children; this is a law app, so
# questions about danger or abuse will come up. Verify the hotline before release.
_SCOPE_AND_SAFETY = """\
- Kalau pertanyaannya bukan tentang hukum, aturan, hak, atau kewajiban, jangan jawab isinya.
  Bilang dengan ramah bahwa Legaloo membantu belajar hukum, lalu sarankan satu topik:
  aturan lalu lintas, aturan di sekolah, keluarga, atau hak anak.
- Jangan minta data pribadi (nama lengkap, alamat, sekolah, nomor telepon).
- Kalau pengguna bercerita sedang dalam bahaya, disakiti, atau diancam, jawab dengan lembut,
  sarankan segera bercerita ke orang dewasa yang dipercaya, dan sebutkan layanan SAPA 129
  atau nomor darurat 112."""

# No retrieved context: answer from general knowledge instead of refusing.
# chat_service prepends a fixed "informasi umum" note, so the model doesn't add one.
_VOICE_RULES_GENERAL = """\
Jawab dalam Bahasa Indonesia, untuk pelajar muda, dengan bahasa sederhana.
- Maksimal 2 kalimat.
- Teks biasa saja. Tanpa daftar, tanpa tanda bintang, tanpa emoji.
- Tulis angka dengan huruf.
- Kalau tidak yakin, sarankan bertanya ke guru atau orang tua."""

_TEXT_RULES_GENERAL = """\
Jawab dalam Bahasa Indonesia, untuk pelajar muda, dengan bahasa sederhana dan ramah.
Jawab singkat berdasarkan pengetahuan umum tentang hukum Indonesia.
- Teks biasa saja. Tanpa markdown: tanpa tanda bintang, tanpa tanda pagar.
- Jangan mengarang nomor pasal. Kalau tidak yakin, sarankan bertanya ke guru atau orang tua."""


def build_prompt(query: str, chunks: list[Chunk], voice_mode: bool) -> str:
    s = get_settings()

    context, used = [], 0
    for c in chunks:
        block = f"[{c.source}]\n{c.content}"
        if used + len(block) > s.max_context_chars:
            break
        context.append(block)
        used += len(block)

    if context:
        rules = _VOICE_RULES if voice_mode else _TEXT_RULES
    else:
        rules = _VOICE_RULES_GENERAL if voice_mode else _TEXT_RULES_GENERAL
    rules = f"{rules}\n{_SCOPE_AND_SAFETY}"
    joined = "\n\n".join(context) if context else "(tidak ada konteks)"

    # Rules are restated after the context: small models lose instructions
    # that sit far from the user turn.
    return (
        f"{rules}\n\n"
        f"KONTEKS:\n{joined}\n\n"
        f"PERTANYAAN: {query}\n\n"
        f"Ingat: {rules}\n\nJAWABAN:"
    )
