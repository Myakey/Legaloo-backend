"""End-to-end smoke test against a running backend (the "Done when" list in CLAUDE.md).

    uv run python scripts/smoke_test.py                       # http://localhost:8000
    uv run python scripts/smoke_test.py https://legaloo-backend.vercel.app

It logs in as the demo account and COMPLETES levels 3 and 4 of course 1, answers
a Judge case (one real Gemini call, 1 Token Hakim) and syncs offline results, so
it changes the database. Re-run db/seed.sql (Part 2 is enough) afterwards to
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
        "login", r.status_code == 200 and body["user"]["name"] == "Budi Santoso", body
    )
    if r.status_code != 200:
        sys.exit(f"cannot continue without a token ({len(failures)} failed)")
    auth = {"authorization": f"Bearer {body['token']}"}

    p = c.get("/me/progress", headers=auth).json()
    check(
        "progress before",
        (p["streakCount"], p["minutesStudied"], p["dailyGoalMinutes"]) == (7, 6, 10)
        and (p["currentCourseId"], p["currentUnitNumber"]) == (1, 2),
        p,
    )
    check(
        "stars and tokens before",
        (p["totalStars"], p["tokensLeft"], p["tokensMax"]) == (18, 7, 7),
        p,
    )

    courses = c.get("/courses", headers=auth).json()
    c1 = courses[0]
    states = [lv["state"] for lv in c1["levels"]]
    check(
        "courses",
        c1["id"] == 1
        and states[:3] == ["COMPLETED", "COMPLETED", "ACTIVE"]
        and c1["progress"] == 0.4
        and c1["isCurrent"] is True,
        c1,
    )
    check(
        "course stars",
        [lv["stars"] for lv in c1["levels"]][:3] == [3, 2, 0]
        and (c1["stars"], c1["maxStars"], c1["judgeUnlocked"]) == (5, 15, False),
        c1,
    )
    c2 = next(x for x in courses if x["id"] == 2)
    check(
        "course 2 judge unlocked",
        (c2["progress"], c2["judgeUnlocked"], c2["judgeMaxStars"]) == (1, True, 9),
        c2,
    )

    lb = c.get("/leaderboard", headers=auth).json()
    check(
        "leaderboard before",
        lb["me"] == {"rank": 6, "displayName": "Budi S.", "totalStars": 18}
        and lb["entries"][4]["displayName"] == "Rina A."
        and "@" not in str(lb),
        lb,
    )

    r = c.get("/courses/1/levels/4/lesson", headers=auth)
    check(
        "locked level 403",
        r.status_code == 403
        and r.json()["detail"] == "Selesaikan level sebelumnya dulu ya!",
        r.text,
    )

    r = c.get("/courses/1/levels/3/lesson", headers=auth)
    kinds = [s["kind"] for s in r.json().get("steps", [])]
    check("lesson 1/3", r.status_code == 200 and "QUIZ" in kinds, r.text)

    r = c.post(
        "/courses/1/levels/3/complete",
        headers=auth,
        json={"attempts": 1, "minutesSpent": 4},
    )
    states = [lv["state"] for lv in r.json()["course"]["levels"]]
    check(
        "complete 1/3",
        r.status_code == 200
        and states[2:4] == ["COMPLETED", "ACTIVE"]
        and r.json()["stars"] == 3,
        r.text,
    )

    p = c.get("/me/progress", headers=auth).json()
    check("progress after", (p["minutesStudied"], p["streakCount"]) == (10, 8), p)
    check("stars after", p["totalStars"] == 21, p)

    lb = c.get("/leaderboard", headers=auth).json()
    check("leaderboard moved up", lb["me"]["rank"] == 5, lb["me"])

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

    with c.stream(
        "POST",
        "/chat",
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


def judge_checks(c: httpx.Client, auth: dict[str, str]) -> None:
    r = c.get("/courses/1/judge", headers=auth)
    check("judge locked 403", r.status_code == 403, r.text)

    r = c.get("/courses/2/judge", headers=auth)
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
    print(
        f"      judge graded={graded} stars={body.get('stars')}: {body.get('feedback')}"
    )

    r = c.post(
        f"/judge/{case['id']}/answer",
        headers=auth,
        json={"verdict": right, "mode": "VERDICT_ONLY"},
    )
    check(
        "judge verdict-only costs no token",
        r.status_code == 200 and r.json()["tokensLeft"] == body["tokensLeft"],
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
        and etag == f'"{bundle["version"]}"'
        and "SPOT" in kinds
        and sum(len(co["judgeCases"]) for co in bundle["courses"]) == 12
        and "keyPoints" not in r.text,
        r.text[:300],
    )
    r = c.get("/content", headers={**auth, "if-none-match": etag or ""})
    check("content 304 when unchanged", r.status_code == 304, r.status_code)

    level4 = {
        "type": "LEVEL_COMPLETE",
        "clientId": str(uuid.uuid4()),
        "playedAt": "2026-01-01T09:00:00+07:00",  # old: completes, minutes dropped
        "courseId": 1,
        "levelId": 4,
        "attempts": 2,
        "minutesSpent": 5,
    }
    locked = {**level4, "clientId": str(uuid.uuid4()), "courseId": 3, "levelId": 3}
    before = c.get("/me/progress", headers=auth).json()["minutesStudied"]
    r = c.post("/sync", headers=auth, json={"events": [level4, locked]})
    res = r.json().get("results", [])
    check(
        "sync applied + rejected",
        r.status_code == 200
        and [x["status"] for x in res] == ["APPLIED", "REJECTED"]
        and res[0]["stars"] == 2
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
        r = c.post("/courses/1/levels/1/complete", headers=auth, json=body)
    check(
        "complete retry with clientId counts once",
        r.status_code == 200 and r.json()["progress"]["minutesStudied"] == before + 1,
        r.text[:300],
    )


if __name__ == "__main__":
    main()
