"""Content authoring rules. Everything an admin saves is checked against what the
Android app can actually render, so a typo in the admin can't crash a lesson.

Rejections are AppError(422, <Indonesian message>, field=<dotted path>), e.g.
field="steps.2.content.options", so the Next.js form can point at the bad input.

Adding a new kind of step (a drag-and-drop game, say) is a 4-place change, and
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
    StepIn,
    StepOut,
)

LEVEL_TYPES = ("LESSON", "PRACTICE")
STEP_KINDS = ("READ", "EXAMPLES", "QUIZ")
MODE_LABELS = {"READ": "MODE BACA", "EXAMPLES": "MODE BACA", "QUIZ": "MODE KUIS"}
EXAMPLE_TONES = ("GOOD", "BAD")

# Keys the Android app maps to its own Compose Canvas drawings. Add a key here
# only after the app can draw it; unknown keys are rejected.
ILLUSTRATIONS = {
    "CROSSING_GREEN": "Lampu penyeberangan hijau, tidak ada mobil",
    "CROSSING_RED_CAR": "Lampu penyeberangan merah, ada mobil datang",
}

QUIZ_OPTIONS = 4
MAX_TITLE = 120
MAX_TEXT = 1000
MAX_MASCOT = 200
MAX_PARAGRAPHS = 8
MAX_EXAMPLES = 4

RULES = {
    "LESSON": "1-2 langkah READ/EXAMPLES, lalu tepat 1 langkah QUIZ di akhir.",
    "PRACTICE": "Tepat 3 langkah QUIZ.",
    "QUIZ": f"Tepat {QUIZ_OPTIONS} pilihan jawaban, tepat 1 yang benar.",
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


_CONTENT_CHECKS = {
    "READ": _check_read,
    "EXAMPLES": _check_examples,
    "QUIZ": _check_quiz,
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
    if level_type == "PRACTICE":
        if kinds != ["QUIZ"] * 3:
            raise _bad("Level latihan harus berisi tepat 3 kuis", field)
        return
    if not 2 <= len(kinds) <= 3 or kinds[-1] != "QUIZ" or "QUIZ" in kinds[:-1]:
        raise _bad(
            "Level pelajaran: 1-2 materi (READ/EXAMPLES), lalu 1 kuis di akhir", field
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
