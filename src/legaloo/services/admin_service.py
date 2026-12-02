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
from .game_rules import GRADED_KINDS

LEVEL_TYPES = ("LESSON", "PRACTICE")
STEP_KINDS = ("READ", "EXAMPLES", "QUIZ", "SPOT")
MODE_LABELS = {
    "READ": "MODE BACA",
    "EXAMPLES": "MODE BACA",
    "QUIZ": "MODE KUIS",
    "SPOT": "MODE MAIN",
}
EXAMPLE_TONES = ("GOOD", "BAD")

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
    "LESSON": "1-2 langkah READ/EXAMPLES, lalu tepat 1 tantangan (QUIZ atau SPOT) di akhir.",
    "PRACTICE": "Tepat 3 tantangan (QUIZ atau SPOT).",
    "QUIZ": f"Tepat {QUIZ_OPTIONS} pilihan jawaban, tepat 1 yang benar.",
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


def _check_read(c: dict[str, Any], f: str) -> dict[str, Any]:
    paras = _list(c.get("paragraphs"), f"{f}.paragraphs", "Paragraf", 1, MAX_PARAGRAPHS)
    return {
        "paragraphs": [
            _text(p, f"{f}.paragraphs.{i}", label="Paragraf")
            for i, p in enumerate(paras)
        ]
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
    return {
        "question": _text(
            c.get("question"), f"{f}.question", max_len=300, label="Pertanyaan"
        ),
        "options": options,
        "feedbackCorrect": _text(
            c.get("feedbackCorrect"), f"{f}.feedbackCorrect", label="Umpan balik benar"
        ),
        "feedbackWrong": _text(
            c.get("feedbackWrong"), f"{f}.feedbackWrong", label="Umpan balik salah"
        ),
    }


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
}


def validate_step(step: StepIn, field: str) -> StepData:
    if step.kind not in STEP_KINDS:
        raise _bad("Jenis langkah tidak dikenal", f"{field}.kind")
    content = _CONTENT_CHECKS[step.kind](
        _dict(step.content, f"{field}.content"), f"{field}.content"
    )
    return StepData(
        kind=step.kind,
        mode_label=MODE_LABELS[step.kind],
        title=_optional_text(step.title, f"{field}.title", MAX_TITLE, "Judul"),
        mascot_message=_optional_text(
            step.mascot_message, f"{field}.mascotMessage", MAX_MASCOT, "Pesan maskot"
        ),
        # Normalized: only the keys the app reads, trimmed. Unknown keys are dropped.
        content=content,
    )


def check_structure(level_type: str, kinds: list[str], field: str = "steps") -> None:
    graded = [k in GRADED_KINDS for k in kinds]
    if level_type == "PRACTICE":
        if len(kinds) != 3 or not all(graded):
            raise _bad(
                "Level latihan harus berisi tepat 3 tantangan (kuis/game)", field
            )
        return
    if not 2 <= len(kinds) <= 3 or not graded[-1] or any(graded[:-1]):
        raise _bad(
            "Level pelajaran: 1-2 materi (READ/EXAMPLES), lalu 1 tantangan "
            "(kuis/game) di akhir",
            field,
        )


def validate_steps(level_type: str, steps: list[StepIn]) -> list[StepData]:
    data = [validate_step(st, f"steps.{i}") for i, st in enumerate(steps)]
    check_structure(level_type, [d.kind for d in data])
    return data


def _level_type(value: Any) -> str:
    if value not in LEVEL_TYPES:
        raise _bad("Jenis level harus LESSON atau PRACTICE", "type")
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
        "level_count": len(c.levels),
        "visible_to_learners": bool(c.levels),
    }


def _course_out(c: CourseRow) -> AdminCourse:
    return AdminCourse(
        **_summary(c),
        levels=[
            LevelSummary(
                position=lv.position,
                type=lv.type,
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
    return AdminMeta(
        level_types=list(LEVEL_TYPES),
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


async def create_course(req: CourseCreate) -> AdminCourse:
    title = _text(req.title, "title", max_len=MAX_TITLE, label="Judul kursus")
    label = _optional_text(req.unit_label, "unitLabel", 60, "Label unit")
    c = await repo.create_course(title, _unit_number(req.unit_number), label)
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
    c = await repo.update_course(course_id, values)
    if c is None:
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    return _course_out(c)


async def delete_course(course_id: int) -> None:
    if not await repo.delete_course(course_id):
        raise AppError(404, MSG_COURSE_NOT_FOUND)


async def reorder_courses(ordered_ids: list[int]) -> list[CourseSummary]:
    if await repo.reorder_courses(ordered_ids) is not None:
        raise _bad("Urutan harus memuat semua kursus tepat satu kali", "courseIds")
    return await list_courses()


async def _locked_course(s: Any, course_id: int) -> CourseRow:
    if not await repo.lock_course(s, course_id):
        raise AppError(404, MSG_COURSE_NOT_FOUND)
    return await repo.get_course(course_id, s)  # type: ignore[return-value]


def _has_level(course: CourseRow, position: int) -> None:
    if not any(lv.position == position for lv in course.levels):
        raise AppError(404, MSG_LEVEL_NOT_FOUND)


async def create_level(course_id: int, req: LevelCreate) -> AdminLevel:
    level_type = _level_type(req.type)
    title = _text(req.title, "title", max_len=MAX_TITLE, label="Judul level")
    steps = validate_steps(level_type, req.steps)
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        last = len(course.levels) + 1
        position = last if req.position is None else req.position
        if not 1 <= position <= last:
            raise _bad(f"Posisi harus 1-{last}", "position")
        await repo.create_level(s, course_id, position, level_type, title, steps)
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
        _has_level(course, position)
        if req.type is not None:
            values["type"] = _level_type(req.type)
            kinds = [st.kind for st in await repo.get_steps(course_id, position, s)]
            try:
                check_structure(values["type"], kinds, "type")
            except AppError as e:
                raise _bad(f"Ubah langkah-langkahnya dulu. {e.detail}", "type") from e
        await repo.update_level(s, course_id, position, values)
        return await _level_out(course_id, position, s)


async def replace_steps(
    course_id: int, position: int, steps: list[StepIn], level_type: str | None = None
) -> AdminLevel:
    new_type = _level_type(level_type) if level_type is not None else None
    async with session.transaction() as s:
        course = await _locked_course(s, course_id)
        level = next((lv for lv in course.levels if lv.position == position), None)
        if level is None:
            raise AppError(404, MSG_LEVEL_NOT_FOUND)
        data = validate_steps(new_type or level.type, steps)
        if new_type and new_type != level.type:
            await repo.update_level(s, course_id, position, {"type": new_type})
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
