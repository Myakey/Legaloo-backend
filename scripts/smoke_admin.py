"""End-to-end check of the admin API against a running backend and a real Postgres.

    uv run python scripts/smoke_admin.py <admin-email> <password> [base-url]

Creates a temporary course "SMOKE TEST", exercises create / insert / reorder /
edit / delete (including that a learner's completion follows its level when
levels are renumbered), and deletes the course again at the end, even on failure.
The account must already be an admin (scripts/make_admin.py).
"""

import sys

import httpx

failures: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  -> {detail}"))
    if not ok:
        failures.append(name)


def quiz(q: str) -> dict:
    return {
        "kind": "QUIZ",
        "mascotMessage": "Pilih jawabanmu!",
        "content": {
            "question": q,
            "options": [{"text": f"Opsi {i}", "correct": i == 0} for i in range(4)],
            "feedbackCorrect": "Benar!",
            "feedbackWrong": "Kurang tepat.",
        },
    }


def lesson(title: str) -> dict:
    read = {
        "kind": "READ",
        "title": title,
        "content": {"paragraphs": [f"Isi {title}."]},
    }
    return {"type": "LESSON", "title": title, "steps": [read, quiz(f"Soal {title}?")]}


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    email, password = sys.argv[1], sys.argv[2]
    base = (sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8000").rstrip("/")
    c = httpx.Client(base_url=base, timeout=60)

    r = c.post("/auth/login", json={"email": email, "password": password})
    if r.status_code != 200:
        sys.exit(f"login failed: {r.text}")
    c.headers["authorization"] = f"Bearer {r.json()['token']}"
    if c.get("/me").json().get("role") != "ADMIN":
        sys.exit("this account is not an admin; run scripts/make_admin.py first")

    r = c.post("/admin/courses", json={"title": "SMOKE TEST", "unitNumber": 1})
    check("create course", r.status_code == 201, r.text)
    course = r.json()
    cid = course["id"]
    try:
        check("new course hidden", course["visibleToLearners"] is False, course)
        check("auto unit label", course["unitLabel"].startswith("KURSUS "), course)
        n_courses = len(c.get("/admin/courses").json())
        check("numbered last", course["number"] == n_courses, course)

        for t in ("A", "B", "C"):
            r = c.post(f"/admin/courses/{cid}/levels", json=lesson(t))
            check(f"append level {t}", r.status_code == 201, r.text)

        r = c.post(f"/admin/courses/{cid}/levels", json={**lesson("X"), "position": 2})
        check("insert at 2", r.status_code == 201 and r.json()["position"] == 2, r.text)
        titles = [lv["title"] for lv in c.get(f"/admin/courses/{cid}").json()["levels"]]
        check("order after insert", titles == ["A", "X", "B", "C"], titles)

        r = c.post(f"/admin/courses/{cid}/levels", json={**lesson("Y"), "position": 9})
        check(
            "bad position 422",
            r.status_code == 422 and r.json()["field"] == "position",
            r.text,
        )

        # Learner view + a completion that must follow its level through renumbering.
        r = c.post(
            f"/courses/{cid}/levels/1/complete",
            json={"correct": True, "minutesSpent": 0},
        )
        check("complete level A", r.status_code == 200, r.text)

        r = c.put(
            f"/admin/courses/{cid}/levels/order", json={"positions": [2, 3, 1, 4]}
        )
        titles = [lv["title"] for lv in r.json()["levels"]]
        check(
            "reorder", r.status_code == 200 and titles == ["X", "B", "A", "C"], r.text
        )

        states = {
            lv["title"]: lv["state"] for lv in c.get(f"/courses/{cid}").json()["levels"]
        }
        check(
            "completion moved with A",
            states == {"X": "ACTIVE", "B": "LOCKED", "A": "COMPLETED", "C": "LOCKED"},
            states,
        )

        r = c.put(
            f"/admin/courses/{cid}/levels/1/steps",
            json={"steps": [quiz("1?"), quiz("2?"), quiz("3?")]},
        )
        check("lesson needs READ first", r.status_code == 422, r.text)
        r = c.patch(f"/admin/courses/{cid}/levels/1", json={"type": "PRACTICE"})
        check(
            "type change blocked by steps",
            r.status_code == 422 and r.json()["field"] == "type",
            r.text,
        )

        r = c.put(
            f"/admin/courses/{cid}/levels/1/steps",
            json={"steps": [{"kind": "EXAMPLES", "content": {"examples": [
                {"label": "CONTOH BAIK", "tone": "GOOD", "caption": "Hijau", "illustration": "CROSSING_GREEN"}
            ]}}, quiz("Q?")]},
        )  # fmt: skip
        check(
            "replace steps",
            r.status_code == 200 and r.json()["steps"][0]["kind"] == "EXAMPLES",
            r.text,
        )

        r = c.get(f"/courses/{cid}/levels/1/lesson")
        check(
            "learner sees new steps",
            r.status_code == 200 and len(r.json()["steps"]) == 2,
            r.text,
        )

        r = c.delete(f"/admin/courses/{cid}/levels/2")
        titles = [lv["title"] for lv in r.json()["levels"]]
        positions = [lv["position"] for lv in r.json()["levels"]]
        check(
            "delete closes gap",
            titles == ["X", "A", "C"] and positions == [1, 2, 3],
            r.text,
        )
        states = [lv["state"] for lv in c.get(f"/courses/{cid}").json()["levels"]]
        check(
            "states after delete", states == ["ACTIVE", "COMPLETED", "LOCKED"], states
        )

        r = c.patch(f"/admin/courses/{cid}", json={"title": "SMOKE TEST 2"})
        check("rename course", r.json().get("title") == "SMOKE TEST 2", r.text)
    finally:
        r = c.delete(f"/admin/courses/{cid}")
        check("delete course", r.status_code == 204, r.text)
        numbers = [x["number"] for x in c.get("/admin/courses").json()]
        check(
            "course numbers compact",
            numbers == list(range(1, len(numbers) + 1)),
            numbers,
        )

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
