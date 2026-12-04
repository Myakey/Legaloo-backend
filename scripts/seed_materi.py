"""Load the 5-unit curriculum (db/materi-seed.json) into the database.

    uv run python scripts/seed_materi.py [--dry-run]

Run after `alembic upgrade head` and before `db/seed.sql` (which adds the Judge
cases and demo accounts for these courses). Re-running is safe:

- Courses get stable ids per jenjang: SD 101-105, SMP 201-206, SMA 301-308
  (100 x jenjang + chapter number). They are upserted; their levels beyond the
  seed are deleted and their steps are rebuilt, so admin edits to THESE courses
  are overwritten. Courses an admin created are kept (numbered after the seed).
- Old courses without a jenjang are archived (is_active = false), not deleted, so
  learners' history stays.
- Each `imagePath` becomes `imageUrl` from db/illustrations.json (written by
  scripts/upload_images.py); `imageBrief` (a note for illustrators) is dropped.
- Every level goes through the admin validators (services/admin_service.py), so
  seeded content is exactly what the admin website can edit and the app renders.
- GAMES replaces one quiz question in two unit-3 levels with a game, as the
  planning allows (unit 3 stays 3 challenges): DRAG in SD bab 3, SPOT in SMP bab 6.
- db/practice-levels/*.json (the app team's format, one level per file) adds a
  PRACTICE level ("Praktik") to a chapter, just before its EXAM; the levels after
  it move one position up. On an existing database the levels are matched by
  unit kind and moved first (ON UPDATE CASCADE takes completions and exam
  attempts along), so the exam keeps its learners' results at its new position.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from legaloo.core.errors import AppError
from legaloo.db import session as db
from legaloo.db.models import Course, LessonStep, Level
from legaloo.schemas.admin import StepIn
from legaloo.services import admin_service

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "db" / "materi-seed.json"
IMAGES = ROOT / "db" / "illustrations.json"
PRACTICE_DIR = ROOT / "db" / "practice-levels"
ID_BASE = {"SD": 100, "SMP": 200, "SMA": 300}
_OFFSET = 10_000

# (jenjang, chapter, unit position, step position) -> replacement step.
GAMES: dict[tuple[str, int, int, int], dict[str, Any]] = {
    # Replaces "Tempat paling aman untuk menyeberang jalan adalah... zebra cross".
    ("SD", 3, 3, 2): {
        "kind": "DRAG",
        "title": "Seberangkan Rina",
        "mascotMessage": "Tarik Rina ke tempat yang aman!",
        "content": {
            "question": "Tarik Rina ke tempat paling aman untuk menyeberang!",
            "scene": "CROSSING_STREET",
            "item": {"id": "rina", "label": "Rina", "startX": 0.2, "startY": 0.36},
            "zones": [
                {
                    "id": "kiri",
                    "label": "",
                    "x": 0.0,
                    "y": 0.38,
                    "w": 0.39,
                    "h": 0.42,
                    "correct": False,
                    "reaction": "CAR_HONK",
                },
                {
                    "id": "zebra",
                    "label": "Zebra cross",
                    "x": 0.4,
                    "y": 0.38,
                    "w": 0.2,
                    "h": 0.42,
                    "correct": True,
                    "reaction": "SAFE_CROSS",
                },
                {
                    "id": "kanan",
                    "label": "",
                    "x": 0.61,
                    "y": 0.38,
                    "w": 0.39,
                    "h": 0.42,
                    "correct": False,
                    "reaction": "CAR_HONK",
                },
            ],
            "feedbackCorrect": "Benar! Zebra cross adalah tempat paling aman untuk "
            "menyeberang.",
            "feedbackWrong": "Hati-hati! Menyeberang di luar zebra cross berbahaya. "
            "Cari garis putih zebra cross.",
        },
    },
    # Replaces "Helm yang wajib dipakai pengendara motor adalah helm... SNI".
    ("SMP", 6, 3, 2): {
        "kind": "SPOT",
        "title": "Temukan Pelanggarannya",
        "mascotMessage": "Ketuk yang melanggar!",
        "content": {
            "instruction": "Temukan 4 pelanggaran di gambar kanan!",
            "scene": "STREET",
            "differences": [
                {
                    "spot": "RIDER_HELMET",
                    "label": "Pengendara motor tanpa helm",
                    "explanation": "Pengemudi sepeda motor wajib memakai helm SNI "
                    "(UU No. 22 Tahun 2009).",
                },
                {
                    "spot": "PASSENGER_HELMET",
                    "label": "Penumpang motor tanpa helm",
                    "explanation": "Penumpang sepeda motor juga wajib memakai helm SNI, "
                    "walaupun jaraknya dekat.",
                },
                {
                    "spot": "UNDERAGE_RIDER",
                    "label": "Anak SMP mengendarai motor",
                    "explanation": "SIM C baru bisa dibuat pada usia 17 tahun, jadi anak "
                    "SMP belum boleh mengendarai motor di jalan raya.",
                },
                {
                    "spot": "PHONE_CROSSING",
                    "label": "Menyeberang sambil main HP",
                    "explanation": "Bermain HP saat menyeberang membuat kita tidak "
                    "melihat kendaraan yang datang.",
                },
            ],
            "maxMistakes": 3,
            "feedbackCorrect": "Hebat, detektif! Kamu menemukan semua pelanggaran.",
            "feedbackWrong": "Belum semua ketemu. Perhatikan helm, pengendara, dan "
            "pejalan kaki.",
        },
    },
}


def _content(content: dict[str, Any], images: dict[str, Any], where: str) -> dict:
    out = {k: v for k, v in content.items() if k not in ("imagePath", "imageBrief")}
    path = content.get("imagePath")
    if path:
        if path not in images:
            sys.exit(f"{where}: {path} is not in {IMAGES.name}; run upload_images.py")
        out["imageUrl"] = images[path]["url"]
    return out


def add_practice_levels(seed: dict[str, Any], files: list[Path]) -> None:
    """Insert each practice level before its chapter's EXAM and renumber.

    GAMES keys use the final positions; they point at unit 3, which comes before
    any practice level, so they don't move.
    """
    for path in files:
        extra = json.loads(path.read_text(encoding="utf-8"))
        code, number = extra["educationLevel"], extra["courseNumber"]
        jenjang = next(j for j in seed["educationLevels"] if j["code"] == code)
        course = next((c for c in jenjang["courses"] if c["number"] == number), None)
        if course is None:
            sys.exit(f"{path.name}: {code} bab {number} is not in the seed")
        if course["title"] != extra.get("courseTitle", course["title"]):
            sys.exit(f"{path.name}: {code} bab {number} is '{course['title']}'")
        levels = course["levels"]
        if any(lv["unitKind"] == extra["level"]["unitKind"] for lv in levels):
            sys.exit(f"{path.name}: {code} bab {number} already has that unit")
        at = next(
            (i for i, lv in enumerate(levels) if lv["unitKind"] == "EXAM"), len(levels)
        )
        levels.insert(at, extra["level"])
        for i, lv in enumerate(levels, start=1):
            lv["position"] = i


def build(seed: dict[str, Any], images: dict[str, Any]) -> list[dict[str, Any]]:
    """Validated courses, ready to write. Exits on the first invalid level."""
    courses = []
    for jenjang in seed["educationLevels"]:
        code = jenjang["code"]
        for c in jenjang["courses"]:
            cid = ID_BASE[code] + c["number"]
            levels = []
            for lv in c["levels"]:
                where = f"{code} bab {c['number']} unit {lv['position']}"
                raw = []
                for st in lv["steps"]:
                    game = GAMES.get(
                        (code, c["number"], lv["position"], st["position"])
                    )
                    src = game or st
                    raw.append(
                        StepIn(
                            kind=src["kind"],
                            title=src.get("title"),
                            mascot_message=src.get("mascotMessage") or None,
                            content=_content(src["content"], images, where),
                        )
                    )
                try:
                    steps = admin_service.validate_steps(
                        lv["type"], raw, lv["unitKind"]
                    )
                except AppError as e:  # say where it failed
                    sys.exit(f"{where}: {e.field} {e.detail}")
                for st, data in zip(lv["steps"], steps, strict=True):
                    game = (code, c["number"], lv["position"], st["position"]) in GAMES
                    if not game and data.mode_label != st["modeLabel"]:
                        print(
                            f"  note {where}: label {st['modeLabel']} -> {data.mode_label}"
                        )
                levels.append(
                    {
                        "position": lv["position"],
                        "type": lv["type"],
                        "unit_kind": lv["unitKind"],
                        "title": lv["title"],
                        "steps": steps,
                    }
                )
            courses.append(
                {
                    "id": cid,
                    "number": c["number"],
                    "title": c["title"],
                    "unit_label": c["unitLabel"],
                    "education_level": code,
                    "objectives": c.get("objectives", []),
                    "legal_basis": c.get("legalBasis", []),
                    "levels": levels,
                }
            )
    return courses


async def _move_by_unit(s: Any, c: dict[str, Any]) -> None:
    """Move existing levels to the seed position of their unit kind (e.g. the
    exam from 5 to 6 when a practice level is inserted before it), so learners'
    completions and exam attempts follow the level (ON UPDATE CASCADE)."""
    target = {lv["unit_kind"]: lv["position"] for lv in c["levels"] if lv["unit_kind"]}
    existing = (
        await s.execute(
            select(Level.position, Level.unit_kind)
            .where(Level.course_id == c["id"])
            .order_by(Level.position)
        )
    ).all()
    moves: dict[int, int] = {}
    seen: set[str] = set()
    for pos, kind in existing:
        if kind in target and kind not in seen:
            seen.add(kind)
            if target[kind] != pos:
                moves[pos] = target[kind]
    if not moves:
        return
    in_the_way = {to for to in moves.values()} - set(moves)
    await s.execute(
        delete(Level).where(Level.course_id == c["id"], Level.position.in_(in_the_way))
    )
    await s.execute(
        update(Level)
        .where(Level.course_id == c["id"], Level.position.in_(list(moves)))
        .values(position=Level.position + _OFFSET)
    )
    for old, new in moves.items():
        await s.execute(
            update(Level)
            .where(Level.course_id == c["id"], Level.position == old + _OFFSET)
            .values(position=new)
        )
    print(f"  moved {c['id']} levels {moves}")


async def write(courses: list[dict[str, Any]]) -> None:
    ids = [c["id"] for c in courses]
    jenjang = sorted({c["education_level"] for c in courses})
    async with db.transaction() as s:
        await s.execute(select(func.pg_advisory_xact_lock(4_242_001)))
        archived = await s.execute(
            update(Course)
            .where(Course.education_level.is_(None), Course.is_active)
            .values(is_active=False)
        )
        # Move every active course of these jenjang out of the way of the numbers.
        await s.execute(
            update(Course)
            .where(Course.education_level.in_(jenjang), Course.is_active)
            .values(number=Course.number + _OFFSET)
        )
        for c in courses:
            await _move_by_unit(s, c)
            values = {
                "number": c["number"],
                "title": c["title"],
                "unit_number": 1,
                "unit_label": c["unit_label"],
                "education_level": c["education_level"],
                "is_active": True,
                "objectives": c["objectives"],
                "legal_basis": c["legal_basis"],
            }
            stmt = insert(Course).values(id=c["id"], **values)
            await s.execute(
                stmt.on_conflict_do_update(index_elements=["id"], set_=values)
            )
            positions = [lv["position"] for lv in c["levels"]]
            await s.execute(
                delete(Level).where(
                    Level.course_id == c["id"], Level.position.not_in(positions)
                )
            )
            for lv in c["levels"]:
                lv_values = {
                    "type": lv["type"],
                    "title": lv["title"],
                    "unit_kind": lv["unit_kind"],
                }
                stmt = insert(Level).values(
                    course_id=c["id"], position=lv["position"], **lv_values
                )
                await s.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["course_id", "position"], set_=lv_values
                    )
                )
        await s.execute(delete(LessonStep).where(LessonStep.course_id.in_(ids)))
        rows = [
            {
                "course_id": c["id"],
                "level_position": lv["position"],
                "position": i,
                "kind": st.kind,
                "mode_label": st.mode_label,
                "title": st.title,
                "mascot_message": st.mascot_message,
                "content": st.content,
            }
            for c in courses
            for lv in c["levels"]
            for i, st in enumerate(lv["steps"], start=1)
        ]
        await s.execute(insert(LessonStep), rows)
        # Admin-made courses of these jenjang go after the seeded chapters.
        for code in jenjang:
            seeded = sum(c["education_level"] == code for c in courses)
            extra = (
                await s.scalars(
                    select(Course.id)
                    .where(
                        Course.education_level == code,
                        Course.is_active,
                        Course.id.not_in(ids),
                    )
                    .order_by(Course.number)
                )
            ).all()
            for n, cid in enumerate(extra, start=seeded + 1):
                await s.execute(update(Course).where(Course.id == cid).values(number=n))
    print(
        f"wrote {len(courses)} courses, "
        f"{sum(len(c['levels']) for c in courses)} levels, {len(rows)} steps; "
        f"archived {archived.rowcount} old course(s)"
    )


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="validate only, no DB")
    args = ap.parse_args()
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    images = json.loads(IMAGES.read_text(encoding="utf-8"))
    add_practice_levels(seed, sorted(PRACTICE_DIR.glob("*.json")))
    courses = build(seed, images)
    by_level = {
        code: sum(c["education_level"] == code for c in courses) for code in ID_BASE
    }
    print(f"validated {len(courses)} courses {by_level}")
    if not args.dry_run:
        await write(courses)


if __name__ == "__main__":
    asyncio.run(main())
