"""End-to-end check of the admin API against a running backend and a real Postgres.

    uv run python scripts/smoke_admin.py <admin-email> <password> [base-url]

Creates a temporary course "SMOKE TEST", exercises create / insert / reorder /
edit / delete (including that a learner's completion follows its level when
levels are renumbered), and deletes the course again at the end, even on failure.
The account must already be an admin (scripts/make_admin.py).

The test course is made in the admin's own jenjang and briefly moved to the
front (chapters unlock in order, so only bab 1 is open to a fresh learner). An
admin without a jenjang gets SMA, permanently (it can't change), which keeps the
test course away from the SD demo accounts.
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
    me = c.get("/me").json()
    if me.get("role") != "ADMIN":
        sys.exit("this account is not an admin; run scripts/make_admin.py first")
    level = me.get("educationLevel")
    if level is None:
        level = "SMA"
        c.put("/me/education-level", json={"educationLevel": level})
        print(f"(admin had no jenjang; set to {level})")

    def chapters() -> list[dict]:
        return [
            x
            for x in c.get("/admin/courses").json()
            if x["educationLevel"] == level and x["isActive"]
        ]

    before = [x["id"] for x in chapters()]
    r = c.post(
        "/admin/courses",
        json={"title": "SMOKE TEST", "unitNumber": 1, "educationLevel": level},
    )
    check("create course", r.status_code == 201, r.text)
    course = r.json()
    cid = course["id"]
    try:
        check("new course hidden", course["visibleToLearners"] is False, course)
        check("auto unit label", course["unitLabel"].startswith("BAB "), course)
        check("numbered last in jenjang", course["number"] == len(before) + 1, course)
        r = c.put("/admin/courses/order", json={"courseIds": [cid, *before]})
        first = next((x for x in r.json() if x["id"] == cid), {})
        check("moved to the front", first.get("number") == 1, r.text[:300])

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
        after = chapters()
        check(
            "jenjang numbers compact and order restored",
            [x["number"] for x in after] == list(range(1, len(after) + 1))
            and [x["id"] for x in after] == before,
            after,
        )

    border_checks(c)

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)


def border_checks(c: httpx.Client) -> None:
    """The shop admin: edit a border's price, then put it back."""
    borders = c.get("/admin/borders").json()
    check(
        "borders listed",
        [b["id"] for b in borders][:1] == ["solid_blue"] and len(borders) >= 6,
        borders,
    )
    old = borders[0]["price"]
    try:
        r = c.patch("/admin/borders/solid_blue", json={"price": old + 1})
        check("edit border price", r.json().get("price") == old + 1, r.text)
        r = c.patch("/admin/borders/solid_blue", json={"price": 0})
        check("price must be > 0", r.status_code == 422, r.text)
    finally:
        c.patch("/admin/borders/solid_blue", json={"price": old})
    r = c.get("/admin/coins", params={"email": "budi@legaloo.id"})
    check(
        "coin ledger per user",
        r.status_code == 200 and isinstance(r.json().get("ledger"), list),
        r.text[:300],
    )


if __name__ == "__main__":
    main()
