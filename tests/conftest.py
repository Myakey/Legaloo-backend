"""Test fixtures. No test may reach a real database or the Gemini API.

- Settings come from env vars set here (they override .env), with a bogus DATABASE_URL.
- The SQLAlchemy engine factory is replaced so any accidental DB access fails loudly.
- `fake_db` swaps the repository functions for an in-memory store. It mirrors the
  state rules from db/queries.sql closely enough to test the services and routes;
  the SQL itself is verified by the smoke test against Supabase.
"""

import os
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient

os.environ.update(
    DATABASE_URL="postgresql://test:test@127.0.0.1:1/blocked",
    GEMINI_API_KEY="test-key",
    JWT_SECRET="test-secret-test-secret-test-secret-123",
    JWT_EXPIRE_DAYS="30",
)

from legaloo.core.config import get_settings
from legaloo.db import session
from legaloo.main import app
from legaloo.repositories import (
    course_repository,
    exam_repository,
    game_repository,
    lesson_repository,
    progress_repository,
    user_repository,
    wallet_repository,
)
from legaloo.repositories.course_repository import CourseState, LevelState
from legaloo.repositories.exam_repository import ExamSummary
from legaloo.repositories.game_repository import JudgeCaseRow, RankRow
from legaloo.repositories.lesson_repository import StepRow
from legaloo.repositories.progress_repository import DayRow, StudyStats
from legaloo.repositories.user_repository import EmailTakenError, UserRow
from legaloo.repositories.wallet_repository import BorderRow, LedgerRow, WalletRow

BUDI_ID = "11111111-1111-4111-8111-111111111111"
# Precomputed bcrypt (cost 4) of "legaloo123" so tests stay fast.
BUDI_HASH = "$2b$04$gsXnlLSlxtS2cLB0ELcB0e4BSpqSADKdRLUsrF52ejVZTRnENAooa"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings.cache_clear()

    def _no_db(*_: Any, **__: Any) -> None:
        raise RuntimeError("tests must not touch the database")

    monkeypatch.setattr(session, "create_async_engine", _no_db)
    monkeypatch.setattr(session, "_engine", None)
    monkeypatch.setattr(session, "_sessionmaker", None)
    yield
    get_settings.cache_clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- fake repositories

# A 5-unit chapter: unit kind per level (the level type follows from it).
CHAPTER = ["INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "EXAM"]
UNIT_TYPE = {"QUIZ": "PRACTICE", "PRACTICE": "PRACTICE", "EXAM": "PRACTICE"}

# id -> (title, unit_number, unit_label, level types, jenjang, unit kinds | None).
# Courses 1 and 2 are old-style (no unit kinds); 10, 11 and 20 are 5-unit chapters.
COURSES = {
    1: ("Hak dan Kewajiban", 2, "KURSUS 1, UNIT 2", ["LESSON"] * 4 + ["PRACTICE"], "SD", None),
    2: ("Aturan Sekolah", 1, "KURSUS 2, UNIT 1", ["LESSON", "LESSON", "PRACTICE"], "SD", None),
    10: ("Mengenal Aturan", 1, "BAB 1", [UNIT_TYPE.get(k, "LESSON") for k in CHAPTER], "SD", CHAPTER),
    11: ("Hak Anak", 1, "BAB 2", [UNIT_TYPE.get(k, "LESSON") for k in CHAPTER], "SD", CHAPTER),
    20: ("Norma", 1, "BAB 1", [UNIT_TYPE.get(k, "LESSON") for k in CHAPTER], "SMP", CHAPTER),
}  # fmt: skip
EXAM_QUESTIONS = 10


def exam_key(i: int) -> int:
    """Correct option of fake exam question i (0-based)."""
    return i % 4


JUDGE_CASE = JudgeCaseRow(
    id=7,
    course_id=2,
    position=1,
    title="Kasus Meja Dicoret",
    scenario="Raka mencoret meja kelas.",
    options=[{"text": t, "correct": i == 1} for i, t in enumerate("ABCD")],
    explanation="Fasilitas sekolah milik bersama.",
    key_points=["Meja milik bersama", "Merusak fasilitas melanggar tata tertib"],
)


@dataclass
class FakeDB:
    users: dict[str, UserRow] = field(default_factory=dict)
    # (course_id, position) -> completion order; higher = more recent
    completions: dict[tuple[str, int, int], int] = field(default_factory=dict)
    minutes_today: dict[str, int] = field(default_factory=dict)
    past_streak: dict[str, int] = field(default_factory=dict)  # days met before today
    recorded: list[tuple[Any, ...]] = field(default_factory=list)
    stars: dict[tuple[str, int, int], int] = field(default_factory=dict)  # best
    judge_best: dict[tuple[str, int], int] = field(default_factory=dict)
    tokens_used: dict[str, int] = field(default_factory=dict)
    claimed: set[tuple[str, Any]] = field(default_factory=set)
    # (uid, course, pos) -> [(score, passed), ...] in attempt order
    exams: dict[tuple[str, int, int], list[tuple[int, bool]]] = field(
        default_factory=dict
    )
    # wallets: uid -> {"coins", "equipped", "bio", "owned": [...]}
    wallets: dict[str, dict[str, Any]] = field(default_factory=dict)
    payouts: dict[tuple[str, str], int] = field(default_factory=dict)
    ledger_rows: list[tuple[str, int, str, str | None, float | None]] = field(
        default_factory=list
    )
    borders: list[BorderRow] = field(
        default_factory=lambda: [
            BorderRow(i, n, p, t, {"type": "solid"}, True, k)
            for k, (i, n, p, t) in enumerate(
                [
                    ("solid_blue", "Biru Legaloo", 100, "SIMPLE"),
                    ("solid_red", "Merah Semangat", 150, "SIMPLE"),
                    ("solid_green", "Hijau Daun", 200, "SIMPLE"),
                    ("gradient_sunset", "Senja", 350, "GRADIENT"),
                    ("gradient_rainbow", "Pelangi", 450, "GRADIENT"),
                    ("pattern_stars", "Malam Berbintang", 500, "PATTERN"),
                ],
                start=1,
            )
        ]
    )
    weekday: int = 3  # get_stats pretends today is Wednesday
    _clock: int = 0

    def complete(self, uid: str, course_id: int, pos: int, stars: int = 3) -> None:
        self._clock += 1
        self.completions[(uid, course_id, pos)] = self._clock
        key = (uid, course_id, pos)
        self.stars[key] = max(self.stars.get(key, 0), stars)

    # --- user_repository
    async def get_by_email(self, email: str) -> UserRow | None:
        return next(
            (u for u in self.users.values() if u.email.lower() == email.lower()), None
        )

    async def get_by_id(self, user_id: str) -> UserRow | None:
        return self.users.get(user_id)

    async def create(
        self, name: str, email: str, password_hash: str, level: str | None = None
    ) -> UserRow:
        if await self.get_by_email(email):
            raise EmailTakenError(email)
        uid = f"00000000-0000-4000-8000-{len(self.users):012d}"
        self.users[uid] = UserRow(uid, name, email, password_hash, 10, "LEARNER", level)
        return self.users[uid]

    async def set_education_level(self, uid: str, level: str) -> UserRow | None:
        u = self.users[uid]
        if u.education_level is not None:
            return None
        self.users[uid] = UserRow(*list(u.__dict__.values())[:6], level)
        return self.users[uid]

    async def delete(self, uid: str) -> str:
        if uid not in self.users:
            return "missing"
        admins = [u for u in self.users.values() if u.is_admin]
        if self.users[uid].is_admin and len(admins) == 1:
            return "last_admin"
        del self.users[uid]  # the real DB cascades; the tests only check the user
        return "deleted"

    # --- course_repository
    def _courses(self, uid: str, level: str | None) -> list[CourseState]:
        """Mirrors db/queries.sql. Simplification: the chapter lock (a course opens
        once every earlier course is done) applies only among 5-unit chapters, so
        the old-style courses 1 and 2 stay independent as in the older tests."""
        visible = {cid: c for cid, c in COURSES.items() if c[4] == level}
        done = {(c, p): t for (u, c, p), t in self.completions.items() if u == uid}
        unfinished = [
            cid
            for cid, (_, _, _, types, _, _) in visible.items()
            if any((cid, i + 1) not in done for i in range(len(types)))
        ]
        recent = sorted(done.items(), key=lambda kv: -kv[1])
        current = next(
            (c for (c, _), _ in recent if c in unfinished),
            unfinished[0] if unfinished else next(iter(visible), 1),
        )
        out = []
        chapters_done = True  # every earlier 5-unit chapter of this jenjang done
        for number, (cid, (title, unit, label, types, lvl, kinds)) in enumerate(
            visible.items(), start=1
        ):
            is_open = chapters_done or kinds is None
            first_open = next(
                (i + 1 for i in range(len(types)) if (cid, i + 1) not in done), None
            )
            levels = []
            for i, t in enumerate(types):
                kind = kinds[i] if kinds else None
                tries = self.exams.get((uid, cid, i + 1), [])
                levels.append(
                    LevelState(
                        id=i + 1,
                        type=t,
                        title=f"Level {i + 1}",
                        state="COMPLETED"
                        if (cid, i + 1) in done
                        else "ACTIVE"
                        if is_open and i + 1 == first_open
                        else "LOCKED",
                        stars=self.stars.get((uid, cid, i + 1), 0),
                        unit_kind=kind,
                        exam_score=tries[0][0] if kind == "EXAM" and tries else None,
                    )
                )
            n_done = sum(lv.state == "COMPLETED" for lv in levels)
            if kinds:
                chapters_done = chapters_done and n_done == len(levels)
            n_cases = int(JUDGE_CASE.course_id == cid)
            star_levels = (
                sum(k in ("QUIZ", "PRACTICE", "EXAM") for k in kinds)
                if kinds
                else len(types)
            )
            out.append(
                CourseState(
                    cid, number, title, unit, label, round(n_done / len(types), 2),
                    cid == current, levels, sum(lv.stars for lv in levels),
                    n_cases, self.judge_best.get((uid, JUDGE_CASE.id), 0) * n_cases,
                    lvl, [], [], star_levels,
                )
            )  # fmt: skip
        return out

    async def list_for_user(
        self, uid: str, level: str | None, session: Any = None
    ) -> list[CourseState]:
        return self._courses(uid, level)

    async def get_for_user(
        self, uid: str, level: str | None, course_id: int, session: Any = None
    ) -> CourseState | None:
        return next((c for c in self._courses(uid, level) if c.id == course_id), None)

    # --- lesson_repository
    async def get_steps(
        self, course_id: int, pos: int, session: Any = None
    ) -> list[StepRow]:
        quiz = {
            "question": "Apa?",
            "options": [{"text": str(i), "correct": i == 0} for i in range(4)],
            "feedbackCorrect": "Benar!",
            "feedbackWrong": "Kurang tepat.",
        }
        course = COURSES.get(course_id, ("", 0, "", [], None, None))
        types, kinds = course[3], course[5]
        if kinds and pos <= len(kinds):
            return self._chapter_steps(kinds[pos - 1], quiz)
        if pos <= len(types) and types[pos - 1] == "PRACTICE":
            return [
                StepRow(i, "QUIZ", "MODE KUIS", None, "Pilih jawabanmu!", quiz)
                for i in (1, 2, 3)
            ]
        return [
            StepRow(
                1, "READ", "MODE BACA", "Judul", "Ayo!", {"paragraphs": ["a", "b"]}
            ),
            StepRow(2, "QUIZ", "MODE KUIS", None, "Pilih jawabanmu!", quiz),
        ]

    @staticmethod
    def _chapter_steps(kind: str, quiz: dict[str, Any]) -> list[StepRow]:
        read = StepRow(1, "READ", "MATERI", "Judul", None, {"paragraphs": ["a"]})
        image = {"imageUrl": "https://x/a.png", "caption": "c", "alt": "a"}
        case = {"story": "s", "analysis": ["a"], "solution": "x"}
        drag = {"question": "Tarik!", "scene": "CROSSING_STREET", "zones": []}
        if kind == "INTRO":
            return [read]
        if kind == "ILLUSTRATED":
            return [read, StepRow(2, "IMAGE", "ILUSTRASI", None, None, image)]
        if kind == "ADVANCED":
            return [read, StepRow(2, "CASE", "CONTOH KASUS", None, None, case)]
        if kind == "PRACTICE":
            return [read] + [
                StepRow(i, "DRAG", "MODE MAIN", None, None, drag) for i in (2, 3, 4)
            ]
        if kind == "QUIZ":
            return [
                StepRow(1, "QUIZ", "KUIS", None, None, quiz),
                StepRow(2, "DRAG", "MODE MAIN", None, None, drag),
                StepRow(3, "QUIZ", "KUIS", None, None, quiz),
            ]
        return [  # EXAM
            StepRow(
                i + 1,
                "QUIZ",
                "KUIS",
                None,
                None,
                {
                    "question": f"Soal {i + 1}?",
                    "category": "BASIC",
                    "options": [
                        {"text": str(j), "correct": j == exam_key(i)} for j in range(4)
                    ],
                    "explanation": f"Pembahasan {i + 1}",
                    "feedbackCorrect": "Benar!",
                    "feedbackWrong": "Kurang tepat.",
                },
            )
            for i in range(EXAM_QUESTIONS)
        ]

    # --- exam_repository
    async def exam_summary(
        self, uid: str, course_id: int, pos: int, session: Any = None
    ) -> ExamSummary:
        tries = self.exams.get((uid, course_id, pos), [])
        return ExamSummary(
            tries[0][0] if tries else None, len(tries), any(p for _, p in tries)
        )

    async def exam_lock(self, *_: Any) -> None:
        return None

    async def add_attempt(
        self, s: Any, uid: str, course_id: int, pos: int, attempt: int, score: int,
        correct: int, total: int, answers: Any, passed: bool, minutes: int,
    ) -> None:  # fmt: skip
        tries = self.exams.setdefault((uid, course_id, pos), [])
        assert attempt == len(tries) + 1
        tries.append((score, passed))

    async def add_minutes(self, s: Any, uid: str, minutes: int) -> None:
        self.minutes_today[uid] = self.minutes_today.get(uid, 0) + minutes

    # --- progress_repository
    async def get_stats(self, uid: str) -> StudyStats:
        today = self.minutes_today.get(uid, 0)
        streak = self.past_streak.get(uid, 0) + (1 if today >= 10 else 0)
        # Pretend today is Wednesday: Mon/Tue met, Wed depends on today's minutes.
        week = [DayRow(False, 12, True), DayRow(False, 12, True)]
        week.append(DayRow(True, today, today >= 10))
        week += [DayRow(False, 0, False)] * 4
        return StudyStats(streak=streak, week=week)

    async def record_completion(
        self,
        session: Any,
        uid: str,
        course_id: int,
        pos: int,
        correct: bool,
        minutes: int,
        stars: int = 3,
        played_at: Any = None,
    ) -> int:
        self.recorded.append((course_id, pos, correct, minutes))
        self.complete(uid, course_id, pos, stars)
        self.minutes_today[uid] = self.minutes_today.get(uid, 0) + minutes
        return self.stars[(uid, course_id, pos)]

    async def claim_client_id(
        self, session: Any, uid: str, client_id: Any, kind: str
    ) -> bool:
        if (uid, client_id) in self.claimed:
            return False
        self.claimed.add((uid, client_id))
        return True

    # --- game_repository
    async def total_stars(self, uid: str) -> int:
        levels = sum(v for (u, _, _), v in self.stars.items() if u == uid)
        return levels + sum(v for (u, _), v in self.judge_best.items() if u == uid)

    async def tokens_used_today(self, uid: str) -> int:
        return self.tokens_used.get(uid, 0)

    async def reserve_token(self, uid: str, max_tokens: int) -> Any:
        if self.tokens_used.get(uid, 0) >= max_tokens:
            return None
        self.tokens_used[uid] = self.tokens_used.get(uid, 0) + 1
        return "today"

    async def refund_token(self, uid: str, day: Any) -> None:
        self.tokens_used[uid] -= 1

    async def leaderboard(self, uid: str, top: int) -> list[RankRow]:
        totals = {u.id: await self.total_stars(u.id) for u in self.users.values()}
        ranked = sorted((t for t in totals.items() if t[1] > 0), key=lambda t: -t[1])
        return [
            RankRow(u, self.users[u].name, total, i)
            for i, (u, total) in enumerate(ranked, start=1)
            if i <= top or u == uid
        ]

    async def list_cases(self, course_id: int, uid: str) -> list[JudgeCaseRow]:
        if course_id != JUDGE_CASE.course_id:
            return []
        best = self.judge_best.get((uid, JUDGE_CASE.id), 0)
        return [JudgeCaseRow(**{**JUDGE_CASE.__dict__, "best_stars": best})]

    async def get_case(self, case_id: int, session: Any = None) -> JudgeCaseRow | None:
        return JUDGE_CASE if case_id == JUDGE_CASE.id else None

    async def record_attempt(
        self, session: Any, uid: str, case_id: int, stars: int, *_: Any
    ) -> int:
        key = (uid, case_id)
        self.judge_best[key] = max(self.judge_best.get(key, 0), stars)
        return self.judge_best[key]

    # --- progress_repository (coins)
    async def streak_and_weekday(self, s: Any, uid: str) -> tuple[int, int]:
        return (await self.get_stats(uid)).streak, self.weekday

    async def level_best(self, s: Any, uid: str, course_id: int, pos: int) -> int:
        return self.stars.get((uid, course_id, pos), 0)

    async def judge_best_stars(self, s: Any, uid: str, case_id: int) -> int:
        return self.judge_best.get((uid, case_id), 0)

    # --- wallet_repository
    async def wallet_ensure(self, s: Any, uid: str) -> None:
        if uid in self.wallets:
            return
        self.wallets[uid] = {"coins": 0, "equipped": None, "bio": "", "owned": []}
        stars = 0
        for (u, c, p), v in self.stars.items():
            if u == uid and v > 0:
                self.payouts[(uid, f"level:{c}:{p}")] = v
                stars += v
        for (u, case_id), v in self.judge_best.items():
            if u == uid and v > 0:
                self.payouts[(uid, f"judge:{case_id}")] = v
                stars += v
        if stars:
            self.wallets[uid]["coins"] = 10 * stars
            self.ledger_rows.append((uid, 10 * stars, "MIGRATION", None, None))

    async def wallet_lock(self, s: Any, uid: str) -> WalletRow:
        await self.wallet_ensure(s, uid)
        return await self.wallet_get(uid)

    async def wallet_get(self, uid: str, session: Any = None) -> WalletRow:
        w = self.wallets[uid]
        return WalletRow(w["coins"], w["equipped"], w["bio"], list(w["owned"]))

    async def paid_stars(self, s: Any, uid: str, source: str) -> int:
        return self.payouts.get((uid, source), 0)

    async def record_payout(
        self, s: Any, uid: str, source: str, best: int, coins: int, mult: float
    ) -> int:
        key = (uid, source)
        self.payouts[key] = max(self.payouts.get(key, 0), best)
        self.wallets[uid]["coins"] += coins
        if coins:
            self.ledger_rows.append((uid, coins, "STARS", source, mult))
        return self.wallets[uid]["coins"]

    async def list_borders(
        self, active_only: bool = True, session: Any = None
    ) -> list[BorderRow]:
        return [b for b in self.borders if b.active or not active_only]

    async def get_border(self, s: Any, border_id: str) -> BorderRow | None:
        return next((b for b in self.borders if b.id == border_id), None)

    async def owns(self, s: Any, uid: str, border_id: str) -> bool:
        return border_id in self.wallets[uid]["owned"]

    async def buy(self, s: Any, uid: str, border: BorderRow) -> None:
        w = self.wallets[uid]
        assert w["coins"] >= border.price  # the DB check constraint
        w["coins"] -= border.price
        w["owned"].append(border.id)
        self.ledger_rows.append((uid, -border.price, "BUY_BORDER", border.id, None))

    async def update_profile(self, s: Any, uid: str, values: dict[str, Any]) -> None:
        w = self.wallets[uid]
        if "bio" in values:
            w["bio"] = values["bio"]
        if "equipped_border" in values:
            w["equipped"] = values["equipped_border"]

    async def update_border(self, border_id: str, values: dict[str, Any]) -> Any:
        for i, b in enumerate(self.borders):
            if b.id == border_id:
                self.borders[i] = BorderRow(**{**b.__dict__, **values})
                return self.borders[i]
        return None

    async def ledger(self, uid: str, limit: int = 200) -> list[LedgerRow]:
        from datetime import UTC, datetime

        rows = [r for r in self.ledger_rows if r[0] == uid][::-1][:limit]
        return [
            LedgerRow(i, d, reason, src, m, datetime.now(UTC))
            for i, (_, d, reason, src, m) in enumerate(rows, start=1)
        ]


@pytest.fixture
def fake_db(monkeypatch: pytest.MonkeyPatch) -> FakeDB:
    db = FakeDB()
    db.users[BUDI_ID] = UserRow(
        BUDI_ID, "Budi Santoso", "budi@legaloo.id", BUDI_HASH, 10, "LEARNER", "SD"
    )
    db.complete(BUDI_ID, 2, 1)
    db.complete(BUDI_ID, 1, 1)
    db.complete(BUDI_ID, 1, 2)
    db.minutes_today[BUDI_ID] = 6
    db.past_streak[BUDI_ID] = 7

    for name in (
        "get_by_email",
        "get_by_id",
        "create",
        "set_education_level",
        "delete",
    ):
        monkeypatch.setattr(user_repository, name, getattr(db, name))
    monkeypatch.setattr(exam_repository, "summary", db.exam_summary)
    monkeypatch.setattr(exam_repository, "lock", db.exam_lock)
    monkeypatch.setattr(exam_repository, "add_attempt", db.add_attempt)
    monkeypatch.setattr(progress_repository, "add_minutes", db.add_minutes)
    for name in ("list_for_user", "get_for_user"):
        monkeypatch.setattr(course_repository, name, getattr(db, name))
    monkeypatch.setattr(lesson_repository, "get_steps", db.get_steps)
    monkeypatch.setattr(progress_repository, "get_stats", db.get_stats)
    monkeypatch.setattr(progress_repository, "record_completion", db.record_completion)
    monkeypatch.setattr(progress_repository, "claim_client_id", db.claim_client_id)
    monkeypatch.setattr(
        progress_repository, "streak_and_weekday", db.streak_and_weekday
    )
    monkeypatch.setattr(progress_repository, "level_best", db.level_best)
    monkeypatch.setattr(game_repository, "judge_best", db.judge_best_stars)
    for name, fake in {
        "ensure": db.wallet_ensure,
        "lock": db.wallet_lock,
        "get": db.wallet_get,
        "paid_stars": db.paid_stars,
        "record_payout": db.record_payout,
        "list_borders": db.list_borders,
        "get_border": db.get_border,
        "owns": db.owns,
        "buy": db.buy,
        "update_profile": db.update_profile,
        "update_border": db.update_border,
        "ledger": db.ledger,
    }.items():
        monkeypatch.setattr(wallet_repository, name, fake)
    for name in (
        "total_stars",
        "tokens_used_today",
        "reserve_token",
        "refund_token",
        "leaderboard",
        "list_cases",
        "get_case",
        "record_attempt",
    ):
        monkeypatch.setattr(game_repository, name, getattr(db, name))

    @asynccontextmanager
    async def _tx():  # type: ignore[no-untyped-def]
        yield object()

    monkeypatch.setattr(session, "transaction", _tx)
    return db


@pytest.fixture
def token(client: TestClient, fake_db: FakeDB) -> str:
    r = client.post(
        "/auth/login", json={"email": "budi@legaloo.id", "password": "legaloo123"}
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture
def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
