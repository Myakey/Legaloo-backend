"""Coins, the border shop, the profile and the PRACTICE unit (PROMPT-backend.md).

Rule rows match the app's GamificationTest.kt. Repositories are the in-memory
FakeDB (conftest.py), where today is a Wednesday (ISO weekday 3) and Budi's
streak is 7, so his weekly streak is 3 and the multiplier x1.5. The SQL (wallet
lock, concurrent purchases, the migration payout) is checked against Postgres by
scripts/smoke_test.py.
"""

import json
import runpy
import uuid
from pathlib import Path
from typing import Any

import pytest
from conftest import (
    BUDI_HASH,
    BUDI_ID,
    CHAPTER,
    COURSES,
    JUDGE_CASE,
    UNIT_TYPE,
    FakeDB,
)
from fastapi.testclient import TestClient

from legaloo.core.errors import AppError
from legaloo.repositories.user_repository import UserRow
from legaloo.schemas.admin import StepIn
from legaloo.services import admin_service, game_rules

ROOT = Path(__file__).resolve().parent.parent
ADMIN_ID = "22222222-2222-4222-8222-222222222222"


@pytest.fixture
def admin_auth(client: TestClient, fake_db: FakeDB) -> dict[str, str]:
    fake_db.users[ADMIN_ID] = UserRow(
        ADMIN_ID, "Admin", "admin@legaloo.id", BUDI_HASH, 10, "ADMIN"
    )
    r = client.post(
        "/auth/login", json={"email": "admin@legaloo.id", "password": "legaloo123"}
    )
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ------------------------------------------------------------------------ rules


@pytest.mark.parametrize(
    ("streak", "weekday", "weekly"),
    [(12, 1, 1), (12, 3, 3), (12, 7, 5), (2, 5, 2), (0, 4, 0)],
)
def test_weekly_streak(streak: int, weekday: int, weekly: int) -> None:
    assert game_rules.weekly_streak(streak, weekday) == weekly


@pytest.mark.parametrize(
    ("prev", "new", "weekly", "coins"),
    [(0, 3, 1, 30), (2, 3, 0, 10), (3, 3, 4, 0), (0, 1, 3, 15), (0, 3, 5, 60),
     (3, 1, 5, 0), (1, 2, 4, 15)],
)  # fmt: skip
def test_coins_for(prev: int, new: int, weekly: int, coins: int) -> None:
    assert game_rules.coins_for(prev, new, weekly) == coins


def test_multiplier_steps() -> None:
    assert [game_rules.coin_multiplier(w) for w in range(6)] == [
        1.0, 1.0, 1.0, 1.5, 1.5, 2.0,
    ]  # fmt: skip


# ------------------------------------------------------------ paying for stars


def test_first_wallet_pays_old_stars(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    w = client.get("/me/wallet", headers=auth).json()
    # 3 seeded completions x 3 stars, 10 coins each, no multiplier.
    assert w == {
        "coins": 90, "ownedBorders": [], "equippedBorder": None, "bio": "",
        "weeklyStreak": 3, "coinMultiplier": 1.5,
    }  # fmt: skip
    assert client.get("/me/wallet", headers=auth).json()["coins"] == 90  # once
    assert [r[2] for r in fake_db.ledger_rows] == ["MIGRATION"]


def test_complete_pays_only_new_stars(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    fake_db.complete(BUDI_ID, 2, 2, stars=3)  # course 2 L3 (PRACTICE) is next
    body = {"correctCount": 2, "minutesSpent": 1}
    r = client.post("/courses/2/levels/3/complete", headers=auth, json=body).json()
    # Migration paid 4 x 3 stars = 120; then 2 new stars x 10 x 1.5 = 30.
    assert (r["stars"], r["coinsEarned"], r["coinMultiplier"]) == (2, 30, 1.5)
    assert r["coinsBalance"] == 150
    r = client.post("/courses/2/levels/3/complete", headers=auth, json=body).json()
    assert (r["coinsEarned"], r["coinsBalance"]) == (0, 150)  # same stars again
    body["correctCount"] = 3
    r = client.post("/courses/2/levels/3/complete", headers=auth, json=body).json()
    assert (r["coinsEarned"], r["coinsBalance"]) == (15, 165)  # 2 -> 3: one star


def test_retry_with_client_id_pays_once(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    body = {"attempts": 1, "minutesSpent": 1, "clientId": str(uuid.uuid4())}
    first = client.post("/courses/1/levels/3/complete", headers=auth, json=body).json()
    again = client.post("/courses/1/levels/3/complete", headers=auth, json=body).json()
    assert first["coinsEarned"] == 45  # 3 stars x 10 x 1.5
    assert (again["coinsEarned"], again["coinsBalance"]) == (0, first["coinsBalance"])


def test_sync_pays_once(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    ev = {
        "type": "LEVEL_COMPLETE", "clientId": str(uuid.uuid4()),
        "playedAt": "2026-12-02T09:00:00+07:00", "courseId": 1, "levelId": 3,
        "attempts": 2,
    }  # fmt: skip
    r = client.post("/sync", headers=auth, json={"events": [ev, ev]}).json()
    assert [(x["status"], x["coinsEarned"]) for x in r["results"]] == [
        ("APPLIED", 30), ("DUPLICATE", 0),
    ]  # fmt: skip
    assert r["coinsBalance"] == 90 + 30


def test_already_paid_stars_are_not_paid_again(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    """A source paid up to 3 earlier (payout kept) earns nothing, even if the
    stored best were lower."""
    client.get("/me/wallet", headers=auth)
    fake_db.payouts[(BUDI_ID, "level:1:3")] = 3
    r = client.post(
        "/courses/1/levels/3/complete", headers=auth, json={"attempts": 1}
    ).json()
    assert (r["stars"], r["coinsEarned"]) == (3, 0)


def test_judge_pays_coins(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    for pos in (1, 2, 3):
        fake_db.complete(BUDI_ID, 2, pos)
    r = client.post(
        f"/judge/{JUDGE_CASE.id}/answer",
        headers=auth,
        json={"verdict": 1, "mode": "VERDICT_ONLY"},
    ).json()
    assert (r["stars"], r["coinsEarned"], r["coinMultiplier"]) == (1, 15, 1.5)
    assert fake_db.payouts[(BUDI_ID, f"judge:{JUDGE_CASE.id}")] == 1


def test_exam_pays_coins_on_first_pass(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    for pos in (1, 2, 3, 4):
        fake_db.complete(BUDI_ID, 10, pos, stars=0 if pos != 3 else 3)
    answers = [i % 4 for i in range(10)]  # all right: 100 -> 3 stars
    r = client.post(
        "/courses/10/levels/5/exam", headers=auth, json={"answers": answers}
    ).json()
    assert (r["bestStars"], r["coinsEarned"]) == (3, 45)
    r = client.post(
        "/courses/10/levels/5/exam", headers=auth, json={"answers": answers}
    ).json()
    assert r["coinsEarned"] == 0  # a retake never changes the stars


# ----------------------------------------------------------- shop and profile


def test_store_and_buy(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    store = client.get("/store/borders", headers=auth).json()
    assert [b["id"] for b in store][:3] == ["solid_blue", "solid_red", "solid_green"]
    assert not any(b["owned"] for b in store)
    r = client.post("/store/borders/solid_blue/buy", headers=auth)  # 90 coins
    assert r.status_code == 409
    assert r.json() == {"detail": "Koinmu kurang 10.", "field": "coins"}
    fake_db.wallets[BUDI_ID]["coins"] = 100
    r = client.post("/store/borders/solid_blue/buy", headers=auth)
    assert r.status_code == 200
    assert (r.json()["coins"], r.json()["ownedBorders"]) == (0, ["solid_blue"])
    r = client.post("/store/borders/solid_blue/buy", headers=auth)
    assert (r.status_code, r.json()["field"]) == (409, "owned")
    assert client.get("/store/borders", headers=auth).json()[0]["owned"] is True
    r = client.post("/store/borders/nope/buy", headers=auth)
    assert (r.status_code, r.json()["field"]) == (404, "border")
    assert fake_db.ledger_rows[-1][1:3] == (-100, "BUY_BORDER")


def test_inactive_border_cannot_be_bought(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    b = fake_db.borders[0]
    fake_db.borders[0] = type(b)(**{**b.__dict__, "active": False})
    assert "solid_blue" not in [
        x["id"] for x in client.get("/store/borders", headers=auth).json()
    ]
    r = client.post("/store/borders/solid_blue/buy", headers=auth)
    assert r.status_code == 404


def test_profile(client: TestClient, auth: dict[str, str], fake_db: FakeDB) -> None:
    r = client.patch("/me/profile", headers=auth, json={"equippedBorder": "solid_red"})
    assert r.status_code == 403
    assert r.json() == {
        "detail": "Beli bingkai ini dulu sebelum dipakai.", "field": "equippedBorder",
    }  # fmt: skip
    fake_db.wallets[BUDI_ID]["owned"].append("solid_red")
    r = client.patch(
        "/me/profile",
        headers=auth,
        json={"equippedBorder": "solid_red", "bio": "  Kelas 5, ingin jadi hakim! "},
    )
    assert (r.json()["equippedBorder"], r.json()["bio"]) == (
        "solid_red", "Kelas 5, ingin jadi hakim!",
    )  # fmt: skip
    r = client.patch("/me/profile", headers=auth, json={"bio": "x" * 121})
    assert (r.status_code, r.json()["field"]) == (422, "bio")
    r = client.patch("/me/profile", headers=auth, json={"clearBorder": True})
    assert r.json()["equippedBorder"] is None
    assert r.json()["bio"] == "Kelas 5, ingin jadi hakim!"  # untouched


def test_import_bio_only_when_empty(client: TestClient, auth: dict[str, str]) -> None:
    r = client.post("/me/wallet/import", headers=auth, json={"bio": "Dari HP"})
    assert r.json()["bio"] == "Dari HP"
    r = client.post("/me/wallet/import", headers=auth, json={"bio": "Lagi"})
    assert r.json()["bio"] == "Dari HP"


def test_wallet_needs_login(client: TestClient) -> None:
    assert client.get("/me/wallet").status_code == 401
    assert client.get("/store/borders").status_code == 401


# --------------------------------------------------------------- PRACTICE unit

PRACTICE_CHAPTER = ["INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "PRACTICE", "EXAM"]


@pytest.fixture
def practice_chapter(monkeypatch: pytest.MonkeyPatch) -> None:
    title, unit, label, _, level, _ = COURSES[10]
    types = [UNIT_TYPE.get(k, "LESSON") for k in PRACTICE_CHAPTER]
    monkeypatch.setitem(
        COURSES, 10, (title, unit, label, types, level, PRACTICE_CHAPTER)
    )


def test_exam_locked_until_practice_done(
    client: TestClient, auth: dict[str, str], practice_chapter: None
) -> None:
    for pos, body in ((1, {}), (2, {}), (3, {"correctCount": 3}), (4, {})):
        client.post(f"/courses/10/levels/{pos}/complete", headers=auth, json=body)
    course = client.get("/courses/10", headers=auth).json()
    assert [lv["unitKind"] for lv in course["levels"]] == PRACTICE_CHAPTER
    assert [lv["state"] for lv in course["levels"]][4:] == ["ACTIVE", "LOCKED"]
    assert course["maxStars"] == 9
    assert client.get("/courses/10/levels/6/lesson", headers=auth).status_code == 403

    r = client.post(
        "/courses/10/levels/5/complete",
        headers=auth,
        json={"correctCount": 3, "hintsUsed": 1},
    ).json()
    assert r["stars"] == 2  # PRACTICE rule, a hint caps at 2
    assert [lv["state"] for lv in r["course"]["levels"]][4:] == ["COMPLETED", "ACTIVE"]


def test_admin_practice_unit_rules() -> None:
    read = StepIn(kind="READ", content={"paragraphs": ["a"]})
    level = json.loads((ROOT / "db/practice-levels/sd-bab1.json").read_text())
    drags = [StepIn(**st) for st in level["level"]["steps"][1:]]
    data = admin_service.validate_steps("PRACTICE", [read, *drags], "PRACTICE")
    assert [d.mode_label for d in data] == ["MODE PRAKTIK"] + ["MODE MAIN"] * 3
    admin_service.validate_steps("PRACTICE", drags, "PRACTICE")  # material optional
    for bad in ([read, *drags[:2]], [read, read, read, *drags], [*drags, read]):
        with pytest.raises(AppError, match="tepat 3 tantangan"):
            admin_service.validate_steps("PRACTICE", bad, "PRACTICE")
    assert admin_service._type_for(None, "PRACTICE") == "PRACTICE"


def test_drag_classroom_scene_and_reactions() -> None:
    level = json.loads((ROOT / "db/practice-levels/sd-bab1.json").read_text())
    trash = level["level"]["steps"][1]
    data = admin_service.validate_step(StepIn(**trash), "steps.0")
    assert data.content["scene"] == "CLASSROOM"
    assert {z["reaction"] for z in data.content["zones"]} == {"MESSY", "DROP_IN"}
    for over, detail in (
        ({"scene": "BEACH"}, "Adegan tidak dikenal"),
        (
            {"zones": [dict(z, reaction="SPLASH") for z in trash["content"]["zones"]]},
            "Reaksi tidak dikenal",
        ),
    ):
        step = {**trash, "content": {**trash["content"], **over}}
        with pytest.raises(AppError, match=detail):
            admin_service.validate_step(StepIn(**step), "steps.0")


def test_meta_lists_new_keys(client: TestClient, admin_auth: Any) -> None:
    meta = client.get("/admin/meta", headers=admin_auth).json()
    assert {"CROSSING_STREET", "CLASSROOM"} <= {s["key"] for s in meta["dragScenes"]}
    assert {"SAFE_CROSS", "CAR_HONK", "DROP_IN", "MESSY"} <= {
        r["key"] for r in meta["dragReactions"]
    }
    assert "PRACTICE" in [u["key"] for u in meta["unitKinds"]]
    assert meta["unitTypes"]["PRACTICE"] == "PRACTICE"


def test_seed_puts_practice_before_the_exam() -> None:
    seed_materi = runpy.run_path(str(ROOT / "scripts/seed_materi.py"), run_name="x")
    seed = json.loads((ROOT / "db/materi-seed.json").read_text(encoding="utf-8"))
    images = json.loads((ROOT / "db/illustrations.json").read_text(encoding="utf-8"))
    seed_materi["add_practice_levels"](
        seed, sorted((ROOT / "db/practice-levels").glob("*.json"))
    )
    courses = {c["id"]: c for c in seed_materi["build"](seed, images)}
    bab1 = courses[101]
    assert [lv["unit_kind"] for lv in bab1["levels"]] == PRACTICE_CHAPTER
    assert [lv["position"] for lv in bab1["levels"]] == [1, 2, 3, 4, 5, 6]
    assert bab1["levels"][4]["title"] == "Ayo Praktik Aturan!"
    # Every other chapter keeps the 5 units.
    assert all(
        [lv["unit_kind"] for lv in c["levels"]] == CHAPTER
        for cid, c in courses.items()
        if cid != 101
    )


# ----------------------------------------------------------------------- admin


def test_admin_borders_and_ledger(
    client: TestClient, auth: dict[str, str], admin_auth: Any, fake_db: FakeDB
) -> None:
    assert client.get("/admin/borders", headers=auth).status_code == 403
    r = client.patch(
        "/admin/borders/solid_red", headers=admin_auth, json={"price": 120}
    )
    assert (r.status_code, r.json()["price"]) == (200, 120)
    r = client.patch("/admin/borders/solid_red", headers=admin_auth, json={"price": 0})
    assert (r.status_code, r.json()["field"]) == (422, "price")
    r = client.patch("/admin/borders/x", headers=admin_auth, json={"active": False})
    assert r.status_code == 404
    client.get("/me/wallet", headers=auth)
    r = client.get(
        "/admin/coins", headers=admin_auth, params={"email": "BUDI@legaloo.id"}
    )
    assert r.status_code == 200, r.text
    assert (r.json()["coins"], r.json()["ledger"][0]["reason"]) == (90, "MIGRATION")
