"""End-to-end smoke test against a running backend (the "Done when" list in CLAUDE.md).

    uv run python scripts/smoke_test.py                       # http://localhost:8000
    uv run python scripts/smoke_test.py https://legaloo-backend.vercel.app

It logs in as the demo account and COMPLETES level 3 of course 1, so it changes
the database. Re-run db/seed.sql (Part 2 is enough) afterwards to reset Budi.
Run it right after a fresh seed: the expected numbers assume seeded state.
"""

import sys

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
        json={"correct": True, "minutesSpent": 4},
    )
    states = [lv["state"] for lv in r.json()["course"]["levels"]]
    check(
        "complete 1/3",
        r.status_code == 200 and states[2:4] == ["COMPLETED", "ACTIVE"],
        r.text,
    )

    p = c.get("/me/progress", headers=auth).json()
    check("progress after", (p["minutesStudied"], p["streakCount"]) == (10, 8), p)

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


if __name__ == "__main__":
    main()
