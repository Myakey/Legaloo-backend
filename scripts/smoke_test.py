"""End-to-end smoke test against a running backend (the "Done when" list in CLAUDE.md).

    uv run python scripts/smoke_test.py                       # http://localhost:8000
    uv run python scripts/smoke_test.py https://legaloo-backend.vercel.app

It logs in as the demo account (SD) and COMPLETES units 3 and 4 of SD bab 3,
buys a border with the coins, retakes the bab 1 exam, answers a Judge case (one real Gemini call, 1 Token
Hakim) and syncs offline results, so it changes the database. Re-run db/seed.sql (Part 2 is enough) afterwards to
reset Budi. Run it right after a fresh seed: the expected numbers assume seeded
state.
"""

import sys
import uuid

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
failures: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  -> {detail}"))
    if not ok:
        failures.append(name)


def main() -> None:
    c = httpx.Client(base_url=BASE, timeout=60)

    r = c.get("/health")
    check("health", r.status_code == 200, r.text)

    r = c.post(
        "/auth/login", json={"email": "budi@legaloo.id", "password": "legaloo123"}
    )
    body = r.json()
    check(
        "login",
        r.status_code == 200
        and body["user"]["name"] == "Budi Santoso"
        and body["user"]["educationLevel"] == "SD",
        body,
    )
    if r.status_code != 200:
        sys.exit(f"cannot continue without a token ({len(failures)} failed)")
    auth = {"authorization": f"Bearer {body['token']}"}

    r = c.post(
        "/auth/register",
        json={"name": "Tanpa Jenjang", "email": "x@x.id", "password": "rahasia123"},
    )
    check(
        "register needs jenjang",
        r.status_code == 422 and r.json()["field"] == "educationLevel",
        r.text,
    )
    r = c.put("/me/education-level", headers=auth, json={"educationLevel": "SMA"})
    check("jenjang immutable 409", r.status_code == 409, r.text)

    p = c.get("/me/progress", headers=auth).json()
    check(
        "progress before",
        (p["streakCount"], p["minutesStudied"], p["dailyGoalMinutes"]) == (7, 6, 10)
        and (p["currentCourseId"], p["currentUnitNumber"]) == (103, 3),
        p,
    )
    check(
        "stars and tokens before",
        (p["totalStars"], p["tokensLeft"], p["tokensMax"]) == (10, 7, 7),
        p,
    )

    courses = c.get("/courses", headers=auth).json()
    by_id = {x["id"]: x for x in courses}
    check("SD courses only", list(by_id) == [101, 102, 103, 104, 105], list(by_id))
    c3 = by_id.get(103, {})
    states = [lv["state"] for lv in c3.get("levels", [])]
    check(
        "current chapter",
        states == ["COMPLETED", "COMPLETED", "ACTIVE", "LOCKED", "LOCKED"]
        and c3["progress"] == 0.4
        and c3["isCurrent"] is True
        and c3["unitLabel"] == "BAB 3"
        and [lv["unitKind"] for lv in c3["levels"]][::2] == ["INTRO", "QUIZ", "EXAM"],
        c3,
    )
    c1, c2 = by_id.get(101, {}), by_id.get(102, {})
    check(
        "SD bab 1 has the practice level before the exam",
        [lv["unitKind"] for lv in c1.get("levels", [])]
        == ["INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "PRACTICE", "EXAM"],
        c1,
    )
    check(
        "finished chapters",
        (c1.get("stars"), c1.get("maxStars"), c1.get("judgeMaxStars")) == (6, 9, 9)
        and c1["levels"][5]["examScore"] == 90
        and (c2["stars"], c2["levels"][4]["examScore"], c2["judgeMaxStars"])
        == (4, 60, 12)
        and c1["judgeUnlocked"]
        and c2["judgeUnlocked"],
        [c1, c2],
    )
    check(
        "later chapter locked",
        all(lv["state"] == "LOCKED" for lv in by_id.get(104, {}).get("levels", [1])),
        by_id.get(104),
    )

    lb = c.get("/leaderboard", headers=auth).json()
    check(
        "leaderboard before",
        lb["me"] == {"rank": 6, "displayName": "Budi S.", "totalStars": 10}
        and lb["entries"][4]["displayName"] == "Rina A."
        and "@" not in str(lb),
        lb,
    )

    r = c.get("/courses/103/levels/4/lesson", headers=auth)
    check(
        "locked level 403",
        r.status_code == 403
        and r.json()["detail"] == "Selesaikan level sebelumnya dulu ya!",
        r.text,
    )
    r = c.get("/courses/104/levels/1/lesson", headers=auth)
    check(
        "locked chapter 403",
        r.status_code == 403 and "ujian bab sebelumnya" in r.json()["detail"],
        r.text,
    )
    r = c.get("/courses/201", headers=auth)
    check("other jenjang 404", r.status_code == 404, r.text)

    r = c.get("/courses/103/levels/2/lesson", headers=auth)
    steps = r.json().get("steps", [])
    url = next(
        (s["content"].get("imageUrl") for s in steps if s["kind"] == "IMAGE"), ""
    )
    check(
        "illustrated unit",
        [s["kind"] for s in steps] == ["READ", "IMAGE"]
        and url.startswith("https://res.cloudinary.com/"),
        r.text[:300],
    )
    img = httpx.get(url, timeout=30) if url else None
    check(
        "illustration loads",
        img is not None and img.status_code == 200 and img.content[:4] == b"\x89PNG",
        img and img.status_code,
    )

    r = c.get("/courses/103/levels/3/lesson", headers=auth)
    kinds = [s["kind"] for s in r.json().get("steps", [])]
    check("quiz unit with DRAG", kinds == ["QUIZ", "DRAG", "QUIZ"], r.text[:300])

    r = c.get("/courses/101/levels/5/lesson", headers=auth)
    steps = r.json().get("steps", [])
    check(
        "practice level (DRAG in CLASSROOM)",
        [s["kind"] for s in steps] == ["READ", "DRAG", "DRAG", "DRAG"]
        and steps[1]["content"]["scene"] == "CLASSROOM"
        and r.json().get("unitKind") == "PRACTICE",
        r.text[:300],
    )

    w = c.get("/me/wallet", headers=auth).json()
    check(
        "wallet created with old stars paid (10 x 10)",
        (w.get("coins"), w.get("ownedBorders"), w.get("equippedBorder"))
        == (100, [], None),
        w,
    )
    mult = w.get("coinMultiplier", 1.0)

    r = c.post(
        "/courses/103/levels/3/complete",
        headers=auth,
        json={"correctCount": 3, "minutesSpent": 4},
    )
    states = [lv["state"] for lv in r.json()["course"]["levels"]]
    check(
        "complete 103/3",
        r.status_code == 200
        and states[2:4] == ["COMPLETED", "ACTIVE"]
        and r.json()["stars"] == 3,
        r.text,
    )
    # The multiplier may go up with today's play (streak 8 -> weekly = ISO weekday).
    earned = r.json().get("coinsEarned")
    mult = r.json().get("coinMultiplier", mult)
    check(
        "coins for 3 new stars",
        earned == round(30 * mult) and r.json().get("coinsBalance") == 100 + earned,
        r.text[-200:],
    )
    wallet_checks(c, auth, 100 + (earned or 0))

    p = c.get("/me/progress", headers=auth).json()
    check("progress after", (p["minutesStudied"], p["streakCount"]) == (10, 8), p)
    check("stars after", (p["totalStars"], p["currentUnitNumber"]) == (13, 4), p)

    lb = c.get("/leaderboard", headers=auth).json()
    check("leaderboard moved up", lb["me"]["rank"] == 5, lb["me"])

    exam_checks(c, auth)
    judge_checks(c, auth)
    offline_checks(c, auth)

    r = c.post("/auth/login", json={"email": "budi@legaloo.id", "password": "salah123"})
    check(
        "wrong password 401",
        r.status_code == 401 and r.json()["detail"] == "Email atau kata sandi salah",
        r.text,
    )

    r = c.get("/courses")
    check("no token 401", r.status_code == 401, r.text)

    r = c.post("/chat", json={"query": "Halo?", "voice_mode": False})
    check("chat needs login 401", r.status_code == 401, r.text)

    delete_account_checks(c)

    with c.stream(
        "POST",
        "/chat",
        headers=auth,
        json={"query": "Apakah penumpang motor wajib pakai helm?", "voice_mode": False},
    ) as resp:
        answer = "".join(resp.iter_text())
    check(
        "chat streams an answer",
        resp.status_code == 200
        and len(answer) > 20
        and "belum bisa menjawab" not in answer,
        answer[:200],
    )
    print(f"\nchat answer: {answer[:300]}")

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)


def delete_account_checks(c: httpx.Client) -> None:
    """Register a throwaway account, earn coins, then delete it."""
    email = f"hapus-{uuid.uuid4().hex[:8]}@legaloo.id"
    creds = {"email": email, "password": "rahasia123"}
    r = c.post(
        "/auth/register",
        json={**creds, "name": "Akun Uji Hapus", "educationLevel": "SMP"},
    )
    check("delete: register throwaway", r.status_code == 201, r.text)
    if r.status_code != 201:
        return
    auth = {"authorization": f"Bearer {r.json()['token']}"}
    c.get("/me/wallet", headers=auth)  # creates wallet rows for the cascade

    r = c.request("DELETE", "/me", headers=auth, json={"password": "salah1234"})
    check("delete: wrong password 403", r.status_code == 403, r.text)
    r = c.request("DELETE", "/me", headers=auth, json={"password": "rahasia123"})
    check("delete: account deleted 204", r.status_code == 204, r.text)
    r = c.get("/me", headers=auth)
    check("delete: token dead 401", r.status_code == 401, r.text)
    r = c.post("/auth/login", json=creds)
    check("delete: login fails 401", r.status_code == 401, r.text)


def wallet_checks(c: httpx.Client, auth: dict[str, str], coins: int) -> None:
    store = c.get("/store/borders", headers=auth).json()
    check(
        "store lists 6 borders",
        [(b["id"], b["price"]) for b in store][:2]
        == [("solid_blue", 100), ("solid_red", 150)]
        and len(store) == 6
        and not any(b["owned"] for b in store),
        store,
    )
    r = c.post("/store/borders/solid_blue/buy", headers=auth)
    check(
        "buy a border",
        r.status_code == 200
        and r.json()["coins"] == coins - 100
        and r.json()["ownedBorders"] == ["solid_blue"],
        r.text,
    )
    r = c.post("/store/borders/solid_blue/buy", headers=auth)
    check(
        "buy twice 409", r.status_code == 409 and r.json()["field"] == "owned", r.text
    )
    r = c.post("/store/borders/pattern_stars/buy", headers=auth)
    check(
        "too few coins 409",
        r.status_code == 409 and r.json()["detail"].startswith("Koinmu kurang"),
        r.text,
    )
    r = c.patch(
        "/me/profile",
        headers=auth,
        json={"bio": " Kelas 5, ingin jadi hakim! ", "equippedBorder": "solid_blue"},
    )
    check(
        "profile bio + border",
        r.status_code == 200
        and (r.json()["bio"], r.json()["equippedBorder"])
        == ("Kelas 5, ingin jadi hakim!", "solid_blue"),
        r.text,
    )
    r = c.patch("/me/profile", headers=auth, json={"equippedBorder": "pattern_stars"})
    check("unowned border 403", r.status_code == 403, r.text)


def exam_checks(c: httpx.Client, auth: dict[str, str]) -> None:
    r = c.get("/courses/102/levels/5/lesson", headers=auth)
    lesson = r.json()
    check(
        "exam lesson hides the key",
        lesson.get("unitKind") == "EXAM"
        and lesson["exam"]["recordedScore"] == 60
        and lesson["exam"]["attemptCount"] == 2
        and len(lesson["steps"]) == 10
        and '"correct"' not in r.text
        and "explanation" not in r.text,
        r.text[:300],
    )
    r = c.post(
        "/courses/101/levels/6/complete", headers=auth, json={"correctCount": 10}
    )
    check("exam refused by /complete", r.status_code == 400, r.text)
    # A retake after passing: counted, but the recorded score and stars stay.
    r = c.post(
        "/courses/101/levels/6/exam", headers=auth, json={"answers": [None] * 10}
    )
    e = r.json()
    check(
        "exam retake changes nothing",
        r.status_code == 200
        and (e["score"], e["attemptNumber"], e["recordedScore"]) == (0, 2, 90)
        and (e["passed"], e["examPassed"], e["bestStars"]) == (False, True, 3)
        and e["coinsEarned"] == 0
        and len(e["review"]) == 10,
        r.text[:400],
    )


def judge_checks(c: httpx.Client, auth: dict[str, str]) -> None:
    r = c.get("/courses/104/judge", headers=auth)
    check("judge locked 403", r.status_code == 403, r.text)

    r = c.get("/courses/101/judge", headers=auth)
    cases = r.json().get("cases", [])
    check(
        "judge cases",
        r.status_code == 200 and len(cases) == 3 and "keyPoints" not in cases[0],
        r.text,
    )
    if not cases:
        return
    case = cases[0]
    right = next(i for i, o in enumerate(case["options"]) if o["correct"])

    r = c.post(
        f"/judge/{case['id']}/answer",
        headers=auth,
        json={"verdict": right, "reasoning": "  "},
    )
    check("judge blank reasoning 422", r.status_code == 422, r.text)

    r = c.post(
        f"/judge/{case['id']}/answer",
        headers=auth,
        json={
            "verdict": right,
            "reasoning": "Meja itu milik bersama semua siswa, jadi harus dijaga. "
            "Mencoret meja melanggar tata tertib, jadi Raka harus membersihkannya.",
        },
    )
    body = r.json()
    graded = body.get("graded")
    check(
        "judge answer",
        r.status_code == 200
        and body["verdictCorrect"] is True
        and body["tokensLeft"] == (6 if graded else 7)
        and body["stars"] >= 1,
        body,
    )
    check(
        "judge pays coins for new stars",
        body.get("coinsEarned") == round(body["stars"] * 10 * body["coinMultiplier"])
        and body.get("coinsBalance") is not None,
        body,
    )
    print(
        f"      judge graded={graded} stars={body.get('stars')}: {body.get('feedback')}"
    )

    r = c.post(
        f"/judge/{case['id']}/answer",
        headers=auth,
        json={"verdict": right, "mode": "VERDICT_ONLY"},
    )
    check(
        "judge verdict-only costs no token, no coins for fewer stars",
        r.status_code == 200
        and r.json()["tokensLeft"] == body["tokensLeft"]
        and r.json()["coinsEarned"] == 0,
        r.text,
    )


def offline_checks(c: httpx.Client, auth: dict[str, str]) -> None:
    r = c.get("/content", headers=auth)
    bundle = r.json()
    kinds = {
        st["kind"]
        for co in bundle.get("courses", [])
        for lv in co["levels"]
        for st in lv["steps"]
    }
    etag = r.headers.get("etag")
    check(
        "content bundle",
        r.status_code == 200
        # Vercel's gzip turns the ETag into its weak form, W/"...".
        and (etag or "").removeprefix("W/") == f'"{bundle["version"]}"'
        and {"DRAG", "IMAGE", "CASE"} <= kinds
        and [co["id"] for co in bundle["courses"]] == [101, 102, 103, 104, 105]
        and sum(len(co["judgeCases"]) for co in bundle["courses"]) == 11
        # Judge key points stay server-side (READ steps do have their own keyPoints).
        and all(
            "keyPoints" not in jc for co in bundle["courses"] for jc in co["judgeCases"]
        ),
        r.text[:300],
    )
    exam_steps = [
        st
        for co in bundle.get("courses", [])
        for lv in co["levels"]
        if lv["unitKind"] == "EXAM"
        for st in lv["steps"]
    ]
    check(
        "content exams without key",
        len(exam_steps) == 50 and all("correct" not in str(st) for st in exam_steps),
        len(exam_steps),
    )
    r = c.get("/content", headers={**auth, "if-none-match": etag or ""})
    check("content 304 when unchanged", r.status_code == 304, r.status_code)

    level4 = {
        "type": "LEVEL_COMPLETE",
        "clientId": str(uuid.uuid4()),
        "playedAt": "2026-01-01T09:00:00+07:00",  # old: completes, minutes dropped
        "courseId": 103,
        "levelId": 4,
        "minutesSpent": 5,
    }
    locked = {**level4, "clientId": str(uuid.uuid4()), "courseId": 104, "levelId": 1}
    exam = {**level4, "clientId": str(uuid.uuid4()), "courseId": 101, "levelId": 6}
    before = c.get("/me/progress", headers=auth).json()["minutesStudied"]
    r = c.post("/sync", headers=auth, json={"events": [level4, locked, exam]})
    res = r.json().get("results", [])
    check(
        "sync applied + rejected",
        r.status_code == 200
        and [x["status"] for x in res] == ["APPLIED", "REJECTED", "REJECTED"]
        and res[0]["stars"] == 0  # unit 4 gives no stars
        and "koneksi" in (res[2]["detail"] or "")
        and res[0]["coinsEarned"] == 0  # no stars, no coins
        and r.json()["coinsBalance"] is not None
        and r.json()["progress"]["minutesStudied"] == before,
        r.text[:400],
    )
    r = c.post("/sync", headers=auth, json={"events": [level4]})
    check(
        "sync re-send is DUPLICATE",
        r.json()["results"][0]["status"] == "DUPLICATE",
        r.text[:300],
    )

    body = {"attempts": 1, "minutesSpent": 1, "clientId": str(uuid.uuid4())}
    for _ in range(2):
        r = c.post("/courses/101/levels/1/complete", headers=auth, json=body)
    check(
        "complete retry with clientId counts once",
        r.status_code == 200 and r.json()["progress"]["minutesStudied"] == before + 1,
        r.text[:300],
    )


if __name__ == "__main__":
    main()
