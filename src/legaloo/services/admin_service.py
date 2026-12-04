"""Content authoring rules. Everything an admin saves is checked against what the
Android app can actually render, so a typo in the admin can't crash a lesson.

Rejections are AppError(422, <Indonesian message>, field=<dotted path>), e.g.
field="steps.2.content.options", so the Next.js form can point at the bad input.

SPOT (spot the difference) is the first game kind. Adding another (a drag-and-drop
game, say) is a 4-place change, and
the Android app must ship support for it first:
  1. STEP_KINDS / MODE_LABELS below and a `_check_<kind>` validator,
  2. the lesson_steps_kind_check constraint (migration + db/models.py),
  3. the schema docs in CLAUDE.md and docs/admin-frontend-prompt.md,
  4. the admin UI form for that kind.
A new drawing or animation the app already has is a 1-line change: ILLUSTRATIONS.
"""

from typing import Any

from ..core.errors import MSG_COURSE_NOT_FOUND, MSG_LEVEL_NOT_FOUND, AppError
from ..db import session
from ..repositories import admin_repository as repo
from ..repositories.admin_repository import CourseRow, StepData
from ..schemas.admin import (
    AdminCourse,
    AdminLevel,
    AdminMeta,
    CourseCreate,
    CourseSummary,
    CourseUpdate,
    IllustrationOut,
    LevelCreate,
    LevelSummary,
    LevelUpdate,
    SceneOut,
    StepIn,
    StepOut,
)
from .game_rules import GRADED_KINDS, UNIT_KINDS

LEVEL_TYPES = ("LESSON", "PRACTICE")
EDUCATION_LEVELS = ("SD", "SMP", "SMA")
STEP_KINDS = ("READ", "EXAMPLES", "QUIZ", "SPOT", "IMAGE", "CASE", "DRAG")
# Steps that only show material (no answer to give).
CONTENT_KINDS = ("READ", "EXAMPLES", "IMAGE", "CASE")
# Base label per kind. Inside a 5-unit chapter some labels follow the unit or the
# question category (see mode_label), matching materi-seed.json.
MODE_LABELS = {
    "READ": "MODE BACA",
    "EXAMPLES": "MODE BACA",
    "QUIZ": "MODE KUIS",
    "SPOT": "MODE MAIN",
    "DRAG": "MODE MAIN",
    "IMAGE": "ILUSTRASI",
    "CASE": "CONTOH KASUS",
}
EXAMPLE_TONES = ("GOOD", "BAD")
QUIZ_CATEGORIES = {
    "BASIC": "Dasar",
    "ILLUSTRATION": "Ilustrasi",
    "ANALYSIS": "Analisis",
}

# Each unit of a 5-unit chapter has a fixed level type.
UNIT_TYPES = {
    "INTRO": "LESSON",
    "ILLUSTRATED": "LESSON",
    "QUIZ": "PRACTICE",
    "ADVANCED": "LESSON",
    "PRACTICE": "PRACTICE",
    "EXAM": "PRACTICE",
}
UNIT_LABELS = {
    "INTRO": "Unit 1: Penjelasan dasar",
    "ILLUSTRATED": "Unit 2: Penjelasan + ilustrasi",
    "QUIZ": "Unit 3: Kuis singkat",
    "ADVANCED": "Unit 4: Materi lanjutan + kasus",
    "PRACTICE": "Praktik: game (sebelum ujian)",
    "EXAM": "Unit 5: Ujian bab",
}
# A PRACTICE unit: optional material first, then exactly this many challenges.
PRACTICE_MAX_MATERIAL = 2
PRACTICE_CHALLENGES = 3
EXAM_QUESTIONS = 10

# Keys the Android app maps to its own Compose Canvas drawings. Add a key here
# only after the app can draw it; unknown keys are rejected.
ILLUSTRATIONS = {
    "CROSSING_GREEN": "Lampu penyeberangan hijau, tidak ada mobil",
    "CROSSING_RED_CAR": "Lampu penyeberangan merah, ada mobil datang",
}

# Scenes for SPOT (spot-the-difference) steps. The app draws each scene twice in
# Compose Canvas: the left picture follows the rules, the right one breaks the
# rule at every spot the step lists. The app owns the drawing and the tap areas,
# so the admin only picks which spots differ. Add a scene or spot here only
# after the app can draw it; unknown keys are rejected.
SCENES: dict[str, dict[str, object]] = {
    "STREET": {
        "description": "Jalan raya dengan zebra cross, lampu pejalan kaki dan motor",
        "spots": {
            "PEDESTRIAN_LIGHT": "Anak menyeberang saat lampu pejalan kaki merah",
            "ZEBRA_CROSS": "Orang menyeberang di luar zebra cross",
            "RIDER_HELMET": "Pengendara motor tidak memakai helm",
            "PASSENGER_HELMET": "Penumpang motor tidak memakai helm",
            "UNDERAGE_RIDER": "Anak berseragam SMP mengendarai motor",
            "PHONE_CROSSING": "Menyeberang sambil bermain HP",
        },
    },
}

# Scenes for DRAG steps: the child drags `item` onto one of the zones. The app
# draws the scene and plays each zone's reaction. Add keys only after the app
# can draw/play them; unknown keys are rejected.
DRAG_SCENES = {
    "CROSSING_STREET": "Jalan raya dengan zebra cross dan mobil yang lewat",
    "CLASSROOM": "Ruang kelas: rak buku kiri (x 0.02 w 0.25 y 0.18 h 0.6), jendela "
    "(x 0.37 w 0.26 y 0.06 h 0.34), kolong meja (x 0.35 w 0.3 y 0.62 h 0.2), tempat "
    "sampah (x 0.74 w 0.24 y 0.5 h 0.4). ID tokoh: trash = bungkus jajan, book = "
    "buku, lainnya tokoh anak.",
}
DRAG_REACTIONS = {
    "SAFE_CROSS": "Tokoh menyeberang dengan aman",
    "CAR_HONK": "Mobil membunyikan klakson (tempat berbahaya)",
    "DROP_IN": "Benda masuk ke tempatnya (tutup terbuka + kilau)",
    "MESSY": "Kelas jadi berantakan (tempat yang salah)",
}
MAX_ZONES = 4

QUIZ_OPTIONS = 4
MAX_DIFFERENCES = 5
MAX_MISTAKES = 5
DEFAULT_MISTAKES = 3
MAX_TITLE = 120
MAX_TEXT = 1000
MAX_MASCOT = 200
MAX_PARAGRAPHS = 8
MAX_EXAMPLES = 4

RULES = {
    "LESSON": "Tanpa unit: 1-2 langkah materi, lalu tepat 1 tantangan (QUIZ/SPOT/DRAG) "
    "di akhir.",
    "PRACTICE": "Tanpa unit: tepat 3 tantangan (QUIZ/SPOT/DRAG). Unit Praktik: 0-2 "
    "langkah materi, lalu tepat 3 tantangan; bintang seperti latihan (3/3 benar = 3), "
    "dan ujian bab terbuka setelah praktik selesai.",
    "INTRO": "Unit 1: 1-3 langkah materi (READ/EXAMPLES/IMAGE/CASE), tanpa tantangan. "
    "Tidak memberi bintang.",
    "ILLUSTRATED": "Unit 2: 1-4 langkah materi, minimal 1 IMAGE. Tidak memberi bintang.",
    "QUIZ": "Unit 3: tepat 3 tantangan (QUIZ/SPOT/DRAG). Bintang dari jawaban benar.",
    "ADVANCED": "Unit 4: 1-5 langkah materi, minimal 1 CASE. Tidak memberi bintang.",
    "EXAM": f"Unit 5: tepat {EXAM_QUESTIONS} QUIZ, dinilai server (KKM 70). "
    "Kunci jawaban tidak dikirim ke aplikasi.",
    "DRAG": "Tarik 1 tokoh ke salah satu zona. Koordinat 0-1 dari lebar/tinggi adegan; "
    "tepat 1 zona benar.",
    "jenjang": "Setiap kursus milik 1 jenjang (SD/SMP/SMA) dan hanya tampil untuk "
    "pelajar jenjang itu. Bab terbuka berurutan.",
    "QUIZ_STEP": f"Tepat {QUIZ_OPTIONS} pilihan jawaban, tepat 1 yang benar.",
    "SPOT": f"Pilih 1 adegan dan 1-{MAX_DIFFERENCES} perbedaan. Gambar kanan melanggar "
    "aturan di setiap perbedaan. Anak harus menemukan semuanya.",
    "position": "Posisi level = nomor level di aplikasi (1, 2, 3, ...). "
    "Menyisipkan, menghapus atau mengurutkan ulang menggeser level lain.",
    "visibility": "Kursus tanpa level tidak tampil di aplikasi.",
    "delete": "Menghapus kursus atau level juga menghapus progres pelajar di sana.",
}


def _bad(detail: str, field: str) -> AppError:
    return AppError(422, detail, field)


# ------------------------------------------------------------------- validation


def _text(
    value: Any, field: str, *, max_len: int = MAX_TEXT, label: str = "Teks"
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _bad(f"{label} wajib diisi", field)
    value = value.strip()
    if len(value) > max_len:
        raise _bad(f"{label} maksimal {max_len} karakter", field)
    return value


def _optional_text(value: Any, field: str, max_len: int, label: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _text(value, field, max_len=max_len, label=label)


def _list(value: Any, field: str, label: str, lo: int, hi: int) -> list[Any]:
    if not isinstance(value, list) or not lo <= len(value) <= hi:
        span = f"tepat {lo}" if lo == hi else f"{lo}-{hi}"
        raise _bad(f"{label} harus berisi {span} item", field)
    return value


def _dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _bad("Format data tidak valid", field)
    return value


def _number01(value: Any, field: str, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _bad(f"{label} harus angka 0-1", field)
    if not 0 <= value <= 1:
        raise _bad(f"{label} harus angka 0-1", field)
    return float(value)


def _image_url(value: Any, field: str, *, required: bool) -> str | None:
    if not required and (value is None or value == ""):
        return None
    url = _text(value, field, max_len=500, label="URL gambar")
    if not url.startswith("https://"):
        raise _bad("URL gambar harus diawali https://", field)
    return url


def _texts(
    value: Any, field: str, label: str, lo: int, hi: int, max_len: int
) -> list[str]:
    items = _list(value, field, label, lo, hi)
    return [
        _text(x, f"{field}.{i}", max_len=max_len, label=label)
        for i, x in enumerate(items)
    ]


def _check_read(c: dict[str, Any], f: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "paragraphs": _texts(
            c.get("paragraphs"), f"{f}.paragraphs", "Paragraf", 1, MAX_PARAGRAPHS,
            MAX_TEXT,
        )
    }  # fmt: skip
    if c.get("keyPoints"):
        out["keyPoints"] = _texts(
            c["keyPoints"], f"{f}.keyPoints", "Poin kunci", 1, 5, 200
        )
    return out


def _check_image(c: dict[str, Any], f: str) -> dict[str, Any]:
    return {
        "imageUrl": _image_url(c.get("imageUrl"), f"{f}.imageUrl", required=True),
        "caption": _text(
            c.get("caption"), f"{f}.caption", max_len=200, label="Keterangan"
        ),
        "alt": _text(c.get("alt"), f"{f}.alt", max_len=600, label="Teks alternatif"),
    }


def _check_case(c: dict[str, Any], f: str) -> dict[str, Any]:
    return {
        "story": _text(c.get("story"), f"{f}.story", label="Cerita kasus"),
        "analysis": _texts(c.get("analysis"), f"{f}.analysis", "Analisis", 1, 5, 400),
        "solution": _text(
            c.get("solution"), f"{f}.solution", label="Kesimpulan solusi"
        ),
    }


def _feedbacks(c: dict[str, Any], f: str) -> dict[str, str]:
    return {
        "feedbackCorrect": _text(
            c.get("feedbackCorrect"), f"{f}.feedbackCorrect", label="Umpan balik benar"
        ),
        "feedbackWrong": _text(
            c.get("feedbackWrong"), f"{f}.feedbackWrong", label="Umpan balik salah"
        ),
    }


def _check_drag(c: dict[str, Any], f: str) -> dict[str, Any]:
    scene = c.get("scene")
    if scene not in DRAG_SCENES:
        raise _bad("Adegan tidak dikenal", f"{f}.scene")
    it = _dict(c.get("item"), f"{f}.item")
    item = {
        "id": _text(it.get("id"), f"{f}.item.id", max_len=40, label="ID tokoh"),
        "label": _text(
            it.get("label"), f"{f}.item.label", max_len=40, label="Nama tokoh"
        ),
        "startX": _number01(it.get("startX"), f"{f}.item.startX", "Posisi X"),
        "startY": _number01(it.get("startY"), f"{f}.item.startY", "Posisi Y"),
    }
    raw_zones = _list(c.get("zones"), f"{f}.zones", "Zona", 2, MAX_ZONES)
    zones, ids = [], set()
    for i, raw in enumerate(raw_zones):
        zf = f"{f}.zones.{i}"
        z = _dict(raw, zf)
        zid = _text(z.get("id"), f"{zf}.id", max_len=40, label="ID zona")
        if zid in ids:
            raise _bad("ID zona tidak boleh dobel", f"{zf}.id")
        ids.add(zid)
        label = z.get("label") or ""
        if not isinstance(label, str) or len(label.strip()) > 40:
            raise _bad("Label zona maksimal 40 karakter", f"{zf}.label")
        x, y = (_number01(z.get(k), f"{zf}.{k}", k.upper()) for k in ("x", "y"))
        w, h = (_number01(z.get(k), f"{zf}.{k}", k.upper()) for k in ("w", "h"))
        if w <= 0 or h <= 0 or x + w > 1.0001 or y + h > 1.0001:
            raise _bad("Zona harus berada di dalam adegan", zf)
        if not isinstance(z.get("correct"), bool):
            raise _bad("Tandai benar atau salah", f"{zf}.correct")
        if z.get("reaction") not in DRAG_REACTIONS:
            raise _bad("Reaksi tidak dikenal", f"{zf}.reaction")
        zones.append(
            {
                "id": zid, "label": label.strip(), "x": x, "y": y, "w": w, "h": h,
                "correct": z["correct"], "reaction": z["reaction"],
            }
        )  # fmt: skip
    if sum(z["correct"] for z in zones) != 1:
        raise _bad("Harus ada tepat 1 zona yang benar", f"{f}.zones")
    return {
        "question": _text(
            c.get("question"), f"{f}.question", max_len=300, label="Instruksi"
        ),
        "scene": scene,
        "item": item,
        "zones": zones,
        **_feedbacks(c, f),
    }


def _check_examples(c: dict[str, Any], f: str) -> dict[str, Any]:
    items = _list(c.get("examples"), f"{f}.examples", "Contoh", 1, MAX_EXAMPLES)
    out = []
    for i, raw in enumerate(items):
        ef = f"{f}.examples.{i}"
        e = _dict(raw, ef)
        tone = e.get("tone")
        if tone not in EXAMPLE_TONES:
            raise _bad("Nada contoh harus GOOD atau BAD", f"{ef}.tone")
        example: dict[str, Any] = {
            "label": _text(e.get("label"), f"{ef}.label", max_len=40, label="Label"),
            "tone": tone,
            "caption": _text(e.get("caption"), f"{ef}.caption", label="Keterangan"),
        }
        ill = e.get("illustration")
        if ill not in (None, ""):
            if ill not in ILLUSTRATIONS:
                raise _bad("Ilustrasi tidak dikenal", f"{ef}.illustration")
            example["illustration"] = ill
        out.append(example)
    return {"examples": out}


def _check_quiz(c: dict[str, Any], f: str) -> dict[str, Any]:
    opts = _list(
        c.get("options"), f"{f}.options", "Pilihan jawaban", QUIZ_OPTIONS, QUIZ_OPTIONS
    )
    options = []
    for i, raw in enumerate(opts):
        o = _dict(raw, f"{f}.options.{i}")
        if not isinstance(o.get("correct"), bool):
            raise _bad("Tandai benar atau salah", f"{f}.options.{i}.correct")
        options.append(
            {
                "text": _text(
                    o.get("text"), f"{f}.options.{i}.text", max_len=200, label="Pilihan"
                ),
                "correct": o["correct"],
            }
        )
    if sum(o["correct"] for o in options) != 1:
        raise _bad("Harus ada tepat 1 jawaban yang benar", f"{f}.options")
    out: dict[str, Any] = {
        "question": _text(
            c.get("question"), f"{f}.question", max_len=300, label="Pertanyaan"
        ),
        "options": options,
        **_feedbacks(c, f),
    }
    category = c.get("category")
    if category not in (None, ""):
        if category not in QUIZ_CATEGORIES:
            raise _bad("Kategori soal tidak dikenal", f"{f}.category")
        out["category"] = category
    url = _image_url(c.get("imageUrl"), f"{f}.imageUrl", required=False)
    if url:
        out["imageUrl"] = url
    explanation = _optional_text(
        c.get("explanation"), f"{f}.explanation", MAX_TEXT, "Pembahasan"
    )
    if explanation:
        out["explanation"] = explanation
    return out


def _check_spot(c: dict[str, Any], f: str) -> dict[str, Any]:
    scene = c.get("scene")
    if scene not in SCENES:
        raise _bad("Adegan tidak dikenal", f"{f}.scene")
    spots: dict[str, str] = SCENES[scene]["spots"]  # type: ignore[assignment]
    items = _list(
        c.get("differences"), f"{f}.differences", "Perbedaan", 1, MAX_DIFFERENCES
    )
    out, seen = [], set()
    for i, raw in enumerate(items):
        df = f"{f}.differences.{i}"
        d = _dict(raw, df)
        spot = d.get("spot")
        if spot not in spots:
            raise _bad("Titik perbedaan tidak ada di adegan ini", f"{df}.spot")
        if spot in seen:
            raise _bad("Titik perbedaan tidak boleh dobel", f"{df}.spot")
        seen.add(spot)
        out.append(
            {
                "spot": spot,
                "label": _text(
                    d.get("label"), f"{df}.label", max_len=120, label="Label"
                ),
                "explanation": _text(
                    d.get("explanation"), f"{df}.explanation", label="Penjelasan"
                ),
            }
        )
    mistakes = c.get("maxMistakes", DEFAULT_MISTAKES)
    if (
        isinstance(mistakes, bool)
        or not isinstance(mistakes, int)
        or not 0 <= mistakes <= MAX_MISTAKES
    ):
        raise _bad(f"Batas salah tebak harus 0-{MAX_MISTAKES}", f"{f}.maxMistakes")
    return {
        "instruction": _text(
            c.get("instruction"), f"{f}.instruction", max_len=200, label="Instruksi"
        ),
        "scene": scene,
        "differences": out,
        "maxMistakes": mistakes,
        "feedbackCorrect": _text(
            c.get("feedbackCorrect"), f"{f}.feedbackCorrect", label="Umpan balik benar"
        ),
        "feedbackWrong": _text(
            c.get("feedbackWrong"), f"{f}.feedbackWrong", label="Umpan balik salah"
        ),
    }


_CONTENT_CHECKS = {
    "READ": _check_read,
    "EXAMPLES": _check_examples,
    "QUIZ": _check_quiz,
    "SPOT": _check_spot,
    "IMAGE": _check_image,
    "CASE": _check_case,
    "DRAG": _check_drag,
}


def mode_label(kind: str, content: dict[str, Any], unit_kind: str | None) -> str:
    """The header label the app shows above a step. Never sent by the admin."""
    if unit_kind is not None:
        if kind == "READ" and unit_kind == "PRACTICE":
            return "MODE PRAKTIK"
        if kind == "READ":
            return "MATERI LANJUTAN" if unit_kind == "ADVANCED" else "MATERI"
        if kind == "QUIZ":
            return "ANALISIS" if content.get("category") == "ANALYSIS" else "KUIS"
    return MODE_LABELS[kind]


def validate_step(step: StepIn, field: str, unit_kind: str | None = None) -> StepData:
    if step.kind not in STEP_KINDS:
        raise _bad("Jenis langkah tidak dikenal", f"{field}.kind")
    content = _CONTENT_CHECKS[step.kind](
        _dict(step.content, f"{field}.content"), f"{field}.content"
    )
    return StepData(
        kind=step.kind,
        mode_label=mode_label(step.kind, content, unit_kind),
        title=_optional_text(step.title, f"{field}.title", MAX_TITLE, "Judul"),
        mascot_message=_optional_text(
            step.mascot_message, f"{field}.mascotMessage", MAX_MASCOT, "Pesan maskot"
        ),
        # Normalized: only the keys the app reads, trimmed. Unknown keys are dropped.
        content=content,
    )


def _check_unit(unit_kind: str, kinds: list[str], field: str) -> None:
    graded = [k in GRADED_KINDS for k in kinds]
    material = [k in CONTENT_KINDS for k in kinds]
    label = UNIT_LABELS[unit_kind]
    if unit_kind == "QUIZ":
        if len(kinds) != 3 or not all(graded):
            raise _bad(f"{label} harus berisi tepat 3 tantangan (kuis/game)", field)
    elif unit_kind == "PRACTICE":
        n = len(kinds) - PRACTICE_CHALLENGES
        if (
            not 0 <= n <= PRACTICE_MAX_MATERIAL
            or not all(graded[n:])
            or not all(material[:n])
        ):
            raise _bad(
                f"{label} harus berisi 0-{PRACTICE_MAX_MATERIAL} langkah materi, lalu "
                f"tepat {PRACTICE_CHALLENGES} tantangan (kuis/game)",
                field,
            )
    elif unit_kind == "EXAM":
        if len(kinds) != EXAM_QUESTIONS or any(k != "QUIZ" for k in kinds):
            raise _bad(f"{label} harus berisi tepat {EXAM_QUESTIONS} soal QUIZ", field)
    else:
        hi = {"INTRO": 3, "ILLUSTRATED": 4, "ADVANCED": 5}[unit_kind]
        if not 1 <= len(kinds) <= hi or not all(material):
            raise _bad(f"{label} harus berisi 1-{hi} langkah materi, tanpa kuis", field)
        need = {"ILLUSTRATED": "IMAGE", "ADVANCED": "CASE"}.get(unit_kind)
        if need and need not in kinds:
            raise _bad(f"{label} harus punya minimal 1 langkah {need}", field)


def check_structure(
    level_type: str,
    kinds: list[str],
    field: str = "steps",
    unit_kind: str | None = None,
) -> None:
    if unit_kind is not None:
        _check_unit(unit_kind, kinds, field)
        return
    graded = [k in GRADED_KINDS for k in kinds]
    if level_type == "PRACTICE":
        if len(kinds) != 3 or not all(graded):
            raise _bad(
                "Level latihan harus berisi tepat 3 tantangan (kuis/game)", field
            )
        return
    if (
        not 2 <= len(kinds) <= 3
        or not graded[-1]
        or any(graded[:-1])
        or any(k not in CONTENT_KINDS for k in kinds[:-1])
    ):
        raise _bad(
            "Level pelajaran: 1-2 materi (READ/EXAMPLES), lalu 1 tantangan "
            "(kuis/game) di akhir",
            field,
        )


def validate_steps(
    level_type: str, steps: list[StepIn], unit_kind: str | None = None
) -> list[StepData]:
    data = [validate_step(st, f"steps.{i}", unit_kind) for i, st in enumerate(steps)]
    check_structure(level_type, [d.kind for d in data], unit_kind=unit_kind)
    return data


def _level_type(value: Any) -> str:
    if value not in LEVEL_TYPES:
        raise _bad("Jenis level harus LESSON atau PRACTICE", "type")
    return value


def _unit_kind(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if value not in UNIT_KINDS:
        raise _bad("Jenis unit tidak dikenal", "unitKind")
    return value


def _type_for(level_type: Any, unit_kind: str | None) -> str:
    """A unit kind fixes the level type; without one the admin picks it."""
    if unit_kind is None:
        return _level_type(level_type)
    if level_type not in (None, "", UNIT_TYPES[unit_kind]):
        raise _bad(
            f"{UNIT_LABELS[unit_kind]} harus berjenis {UNIT_TYPES[unit_kind]}", "type"
        )
    return UNIT_TYPES[unit_kind]


def _education_level(value: Any) -> str:
    if value not in EDUCATION_LEVELS:
        raise _bad("Pilih jenjang SD, SMP atau SMA", "educationLevel")
    return value


def _unit_number(value: int) -> int:
    if not 1 <= value <= 99:
        raise _bad("Nomor unit harus 1-99", "unitNumber")
    return value


# ----------------------------------------------------------------------- shapes


def _summary(c: CourseRow) -> dict[str, Any]:
    return {
        "id": c.id,
        "number": c.number,
        "title": c.title,
        "unit_number": c.unit_number,
        "unit_label": c.unit_label,
        "education_level": c.education_level,
        "is_active": c.is_active,
        "objectives": c.objectives,
        "legal_basis": c.legal_basis,
        "level_count": len(c.levels),
        "visible_to_learners": bool(
            c.levels and c.is_active and c.education_level is not None
        ),
    }


def _course_out(c: CourseRow) -> AdminCourse:
    return AdminCourse(
        **_summary(c),
        levels=[
            LevelSummary(
                position=lv.position,
                type=lv.type,
                unit_kind=lv.unit_kind,
                title=lv.title,
                step_count=lv.step_count,
            )
            for lv in c.levels
        ],
    )


async def _level_out(course_id: int, position: int, s: Any = None) -> AdminLevel:
    course = await repo.get_course(course_id, s)
    if course is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    level = next((lv for lv in course.levels if lv.position == position), None)
    if level is None:
        raise AppError(404, MSG_LEVEL_NOT_FOUND)
    steps = await repo.get_steps(course_id, position, s)
    return AdminLevel(
        course_id=course_id,
        position=position,
        type=level.type,
        unit_kind=level.unit_kind,
        title=level.title,
        steps=[
            StepOut(
                position=i,
                kind=st.kind,
                mode_label=st.mode_label,
                title=st.title,
                mascot_message=st.mascot_message,
                content=st.content,
            )
            for i, st in enumerate(steps, start=1)
        ],
    )


# ---------------------------------------------------------------------- service


def meta() -> AdminMeta:
    def pairs(d: dict[str, str]) -> list[IllustrationOut]:
        return [IllustrationOut(key=k, description=v) for k, v in d.items()]

    return AdminMeta(
        education_levels=list(EDUCATION_LEVELS),
        level_types=list(LEVEL_TYPES),
        unit_kinds=pairs(UNIT_LABELS),
        unit_types=UNIT_TYPES,
        quiz_categories=pairs(QUIZ_CATEGORIES),
        drag_scenes=pairs(DRAG_SCENES),
        drag_reactions=pairs(DRAG_REACTIONS),
        exam_questions=EXAM_QUESTIONS,
        step_kinds=list(STEP_KINDS),
        mode_labels=MODE_LABELS,
        example_tones=list(EXAMPLE_TONES),
        illustrations=[
            IllustrationOut(key=k, description=d) for k, d in ILLUSTRATIONS.items()
        ],
        scenes=[
            SceneOut(
                key=k,
                description=str(v["description"]),
                spots=[
                    IllustrationOut(key=sk, description=sd)
                    for sk, sd in v["spots"].items()  # type: ignore[attr-defined]
                ],
            )
            for k, v in SCENES.items()
        ],
        rules=RULES,
    )


async def list_courses() -> list[CourseSummary]:
    return [CourseSummary(**_summary(c)) for c in await repo.list_courses()]


async def get_course(course_id: int) -> AdminCourse:
    c = await repo.get_course(course_id)
    if c is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    return _course_out(c)


def _course_texts(value: list[str], field: str, label: str) -> list[str]:
    if not value:
        return []
    return _texts(value, field, label, 0, 10, 300)


async def create_course(req: CourseCreate) -> AdminCourse:
    title = _text(req.title, "title", max_len=MAX_TITLE, label="Judul kursus")
    level = _education_level(req.education_level)
    label = _optional_text(req.unit_label, "unitLabel", 60, "Label unit")
    c = await repo.create_course(
        title,
        _unit_number(req.unit_number),
        label,
        level,
        _course_texts(req.objectives, "objectives", "Tujuan"),
        _course_texts(req.legal_basis, "legalBasis", "Dasar hukum"),
    )
    return _course_out(c)


async def update_course(course_id: int, req: CourseUpdate) -> AdminCourse:
    values: dict[str, Any] = {}
    if req.title is not None:
        values["title"] = _text(
            req.title, "title", max_len=MAX_TITLE, label="Judul kursus"
        )
    if req.unit_number is not None:
        values["unit_number"] = _unit_number(req.unit_number)
    if req.unit_label is not None:
        values["unit_label"] = _text(
            req.unit_label, "unitLabel", max_len=60, label="Label unit"
        )
    if req.objectives is not None:
        values["objectives"] = _course_texts(req.objectives, "objectives", "Tujuan")
    if req.legal_basis is not None:
        values["legal_basis"] = _course_texts(
            req.legal_basis, "legalBasis", "Dasar hukum"
        )
    if req.is_active is not None:
        values["is_active"] = req.is_active
    c = await repo.update_course(course_id, values)
    if c is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    return _course_out(c)


async def delete_course(course_id: int) -> None:
    if not await repo.delete_course(course_id):
        raise AppError(404, MSG_COURSE_NOT_FOUND)


async def reorder_courses(ordered_ids: list[int]) -> list[CourseSummary]:
    if await repo.reorder_courses(ordered_ids) is not None:
        raise _bad(
            "Urutan harus memuat semua kursus aktif dari satu jenjang tepat satu kali",
            "courseIds",
        )
    return await list_courses()


async def _locked_course(s: Any, course_id: int) -> CourseRow:
    if not await repo.lock_course(s, course_id):
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    return await repo.get_course(course_id, s)  # type: ignore[return-value]


def _has_level(course: CourseRow, position: int) -> None:
    if not any(lv.position == position for lv in course.levels):
        raise AppError(404, MSG_LEVEL_NOT_FOUND)


async def create_level(course_id: int, req: LevelCreate) -> AdminLevel:
    unit_kind = _unit_kind(req.unit_kind)
    level_type = _type_for(req.type, unit_kind)
    title = _text(req.title, "title", max_len=MAX_TITLE, label="Judul level")
    steps = validate_steps(level_type, req.steps, unit_kind)
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        last = len(course.levels) + 1
        position = last if req.position is None else req.position
        if not 1 <= position <= last:
            raise _bad(f"Posisi harus 1-{last}", "position")
        await repo.create_level(
            s, course_id, position, level_type, title, steps, unit_kind
        )
        return await _level_out(course_id, position, s)


async def get_level(course_id: int, position: int) -> AdminLevel:
    return await _level_out(course_id, position)


async def update_level(course_id: int, position: int, req: LevelUpdate) -> AdminLevel:
    values: dict[str, Any] = {}
    if req.title is not None:
        values["title"] = _text(
            req.title, "title", max_len=MAX_TITLE, label="Judul level"
        )
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        level = next((lv for lv in course.levels if lv.position == position), None)
        if level is None:
            raise AppError(404, MSG_LEVEL_NOT_FOUND)
        unit_kind = level.unit_kind
        if "unit_kind" in req.model_fields_set:
            unit_kind = _unit_kind(req.unit_kind)
        if req.type is not None or unit_kind != level.unit_kind:
            new_type = _type_for(
                req.type or (None if unit_kind else level.type), unit_kind
            )
            kinds = [st.kind for st in await repo.get_steps(course_id, position, s)]
            try:
                check_structure(new_type, kinds, "type", unit_kind)
            except AppError as e:
                raise _bad(f"Ubah langkah-langkahnya dulu. {e.detail}", "type") from e
            values["type"] = new_type
            values["unit_kind"] = unit_kind
        await repo.update_level(s, course_id, position, values)
        return await _level_out(course_id, position, s)


async def replace_steps(
    course_id: int,
    position: int,
    steps: list[StepIn],
    level_type: str | None = None,
    unit_kind: Any = ...,
) -> AdminLevel:
    """`unit_kind` left as ... keeps the level's unit kind; None removes it."""
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        level = next((lv for lv in course.levels if lv.position == position), None)
        if level is None:
            raise AppError(404, MSG_LEVEL_NOT_FOUND)
        kind = level.unit_kind if unit_kind is ... else _unit_kind(unit_kind)
        if kind is not None:
            new_type = _type_for(level_type, kind)
        else:
            new_type = _level_type(level_type) if level_type else level.type
        data = validate_steps(new_type, steps, kind)
        if new_type != level.type or kind != level.unit_kind:
            await repo.update_level(
                s, course_id, position, {"type": new_type, "unit_kind": kind}
            )
        await repo.replace_steps(s, course_id, position, data)
        return await _level_out(course_id, position, s)


async def delete_level(course_id: int, position: int) -> AdminCourse:
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        _has_level(course, position)
        await repo.delete_level(s, course_id, position)
        return _course_out(await repo.get_course(course_id, s))  # type: ignore[arg-type]


async def reorder_levels(course_id: int, ordered: list[int]) -> AdminCourse:
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        if sorted(ordered) != [lv.position for lv in course.levels]:
            raise _bad("Urutan harus memuat semua level tepat satu kali", "positions")
        await repo.reorder_levels(s, course_id, ordered)
        return _course_out(await repo.get_course(course_id, s))  # type: ignore[arg-type]
