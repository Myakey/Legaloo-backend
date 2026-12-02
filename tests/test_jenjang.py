"""Education levels (jenjang), 5-unit chapters and server-graded exams.

Fake data (conftest.py): Budi is SD. Courses 10 and 11 are SD 5-unit chapters
(11 opens once 10 is done), 20 is an SMP chapter. Fake exam question i has
option i % 4 as its answer.
"""

from types import SimpleNamespace
from typing import Any

import pytest
from conftest import BUDI_HASH, EXAM_QUESTIONS, FakeDB, exam_key
from fastapi.testclient import TestClient

from legaloo.core.errors import AppError
from legaloo.repositories import game_repository
from legaloo.repositories.game_repository import ContentRows
from legaloo.repositories.user_repository import UserRow
from legaloo.schemas.admin import StepIn
from legaloo.services import admin_service, game_rules

OLD_ID = "44444444-4444-4444-8444-444444444444"
NEED_LEVEL = {"detail": "Pilih jenjang pendidikanmu dulu ya", "field": "educationLevel"}


def _answers(n_correct: int) -> list[int | None]:
    return [
        exam_key(i) if i < n_correct else (exam_key(i) + 1) % 4
        for i in range(EXAM_QUESTIONS)
    ]


@pytest.fixture
def old_auth(client: TestClient, fake_db: FakeDB) -> dict[str, str]:
    """An account made before jenjang existed (education_level NULL)."""
    fake_db.users[OLD_ID] = UserRow(OLD_ID, "Lama Sekali", "lama@x.id", BUDI_HASH, 10)
    r = client.post(
        "/auth/login", json={"email": "lama@x.id", "password": "legaloo123"}
    )
    assert r.json()["user"]["educationLevel"] is None
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _finish_units_1_to_4(client: TestClient, auth: dict[str, str], cid: int) -> None:
    for pos, body in ((1, {}), (2, {}), (3, {"correctCount": 3}), (4, {})):
        r = client.post(
            f"/courses/{cid}/levels/{pos}/complete", headers=auth, json=body
        )
        assert r.status_code == 200, r.text


def _exam(client: TestClient, auth: dict[str, str], n: int, cid: int = 10) -> Any:
    return client.post(
        f"/courses/{cid}/levels/5/exam",
        headers=auth,
        json={"answers": _answers(n), "minutesSpent": 5},
    )


# ------------------------------------------------------------------ registering


@pytest.mark.parametrize("value", ["", "TK", None, "sd x"])
def test_register_requires_education_level(
    client: TestClient, fake_db: FakeDB, value: Any
) -> None:
    body = {"name": "Andi Wijaya", "email": "andi@x.id", "password": "rahasia123"}
    if value is not None or value == "":
        body["educationLevel"] = value
    r = client.post("/auth/register", json=body)
    assert r.status_code == 422
    assert r.json() == {"detail": "Pilih jenjang pendidikan", "field": "educationLevel"}
    r = client.post("/auth/register", json={**body, "educationLevel": None})
    assert r.json()["field"] == "educationLevel"


def test_register_stores_level(client: TestClient, fake_db: FakeDB) -> None:
    body = {
        "name": "Andi",
        "email": "a@x.id",
        "password": "rahasia123",
        "educationLevel": "sma",
    }
    r = client.post("/auth/register", json=body)
    assert r.status_code == 201 and r.json()["user"]["educationLevel"] == "SMA"


def test_level_is_immutable(client: TestClient, auth: dict[str, str]) -> None:
    r = client.put("/me/education-level", headers=auth, json={"educationLevel": "SMA"})
    assert r.status_code == 409
    assert r.json() == {
        "detail": "Jenjang pendidikan sudah dipilih dan tidak dapat diubah",
        "field": "educationLevel",
    }
    assert client.get("/me", headers=auth).json()["educationLevel"] == "SD"


def test_old_account_picks_level_once(
    client: TestClient, old_auth: dict[str, str]
) -> None:
    for path in (
        "/courses",
        "/courses/10",
        "/me/progress",
        "/content",
        "/courses/2/judge",
    ):
        r = client.get(path, headers=old_auth)
        assert (r.status_code, r.json()) == (409, NEED_LEVEL), path
    assert client.get("/leaderboard", headers=old_auth).status_code == 200

    bad = client.put(
        "/me/education-level", headers=old_auth, json={"educationLevel": "X"}
    )
    assert bad.status_code == 422 and bad.json()["field"] == "educationLevel"
    r = client.put(
        "/me/education-level", headers=old_auth, json={"educationLevel": "SMP"}
    )
    assert r.status_code == 200 and r.json()["educationLevel"] == "SMP"
    again = client.put(
        "/me/education-level", headers=old_auth, json={"educationLevel": "SD"}
    )
    assert again.status_code == 409
    assert [c["id"] for c in client.get("/courses", headers=old_auth).json()] == [20]


def test_other_levels_courses_are_404(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get("/courses/20", headers=auth).status_code == 404
    assert client.get("/courses/20/levels/1/lesson", headers=auth).status_code == 404
    r = client.post("/courses/20/levels/1/complete", headers=auth, json={})
    assert r.status_code == 404


# ---------------------------------------------------------------- unit stars


def test_chapter_nodes_and_max_stars(client: TestClient, auth: dict[str, str]) -> None:
    c = client.get("/courses/10", headers=auth).json()
    assert [lv["unitKind"] for lv in c["levels"]] == [
        "INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "EXAM",
    ]  # fmt: skip
    assert c["maxStars"] == 6  # units 3 and 5 only
    assert [lv["state"] for lv in c["levels"]] == ["ACTIVE"] + ["LOCKED"] * 4


def test_reading_units_give_no_stars(client: TestClient, auth: dict[str, str]) -> None:
    r = client.post("/courses/10/levels/1/complete", headers=auth, json={"attempts": 1})
    assert (r.json()["stars"], r.json()["bestStars"]) == (0, 0)
    assert r.json()["course"]["levels"][0]["state"] == "COMPLETED"


def test_quiz_unit_uses_practice_rule(
    client: TestClient, auth: dict[str, str], fake_db: FakeDB
) -> None:
    for pos in (1, 2):
        client.post(f"/courses/10/levels/{pos}/complete", headers=auth, json={})
    lesson = client.get("/courses/10/levels/3/lesson", headers=auth).json()
    assert [s["kind"] for s in lesson["steps"]] == ["QUIZ", "DRAG", "QUIZ"]
    body = {"correctCount": 3, "hintsUsed": 1}
    r = client.post("/courses/10/levels/3/complete", headers=auth, json=body)
    assert r.json()["stars"] == 2  # a hint caps at 2


def test_rules() -> None:
    assert [game_rules.exam_stars(s) for s in (100, 90, 89, 80, 79, 70, 69, 0)] == [
        3, 3, 2, 2, 1, 1, 0, 0,
    ]  # fmt: skip
    assert game_rules.exam_score(7, 10) == 70 and game_rules.exam_score(2, 3) == 67
    for kind in ("INTRO", "ILLUSTRATED", "ADVANCED"):
        assert game_rules.level_stars("LESSON", 1, attempts=1, unit_kind=kind) == 0
    assert game_rules.level_stars("PRACTICE", 3, correct_count=2, unit_kind="QUIZ") == 2
    assert game_rules.level_stars("LESSON", 1, attempts=1) == 3  # old content


# ---------------------------------------------------------------------- exams


def test_exam_lesson_hides_the_key(client: TestClient, auth: dict[str, str]) -> None:
    _finish_units_1_to_4(client, auth, 10)
    lesson = client.get("/courses/10/levels/5/lesson", headers=auth).json()
    assert lesson["unitKind"] == "EXAM"
    assert lesson["exam"] == {
        "recordedScore": None, "attemptCount": 0, "passed": False,
        "passingScore": 70, "questionCount": 10,
    }  # fmt: skip
    step = lesson["steps"][0]["content"]
    assert set(step) == {"question", "category", "options"}
    assert step["options"][0] == {"text": "0"}


def test_exam_scoring_first_attempt_is_recorded(
    client: TestClient, auth: dict[str, str]
) -> None:
    assert _exam(client, auth, 10).status_code == 403  # units 1-4 first
    _finish_units_1_to_4(client, auth, 10)

    r = _exam(client, auth, 6).json()
    assert (r["score"], r["attemptNumber"], r["isFirstAttempt"]) == (60, 1, True)
    assert (r["recordedScore"], r["passed"], r["examPassed"]) == (60, False, False)
    assert (r["stars"], r["bestStars"], r["nextCourseUnlocked"]) == (0, 0, False)
    assert r["course"]["levels"][4] | {"examScore": 60} == r["course"]["levels"][4]
    assert r["course"]["levels"][4]["state"] == "ACTIVE"
    locked = client.get("/courses/11/levels/1/lesson", headers=auth)
    assert locked.status_code == 403
    assert (
        locked.json()["detail"]
        == "Raih nilai minimal 70 di ujian bab sebelumnya dulu ya!"
    )
    assert r["review"][9] == {
        "position": 10, "selectedIndex": (exam_key(9) + 1) % 4,
        "correctIndex": exam_key(9), "correct": False, "explanation": "Pembahasan 10",
    }  # fmt: skip

    r = _exam(client, auth, 9).json()
    assert (r["score"], r["attemptNumber"], r["recordedScore"]) == (90, 2, 60)
    assert (r["passed"], r["examPassed"], r["nextCourseUnlocked"]) == (True, True, True)
    assert (r["stars"], r["bestStars"]) == (3, 3)  # first passing attempt: 90
    assert r["course"]["levels"][4]["state"] == "COMPLETED"
    assert r["course"]["levels"][4]["examScore"] == 60
    nxt = client.get("/courses/11", headers=auth).json()
    assert nxt["levels"][0]["state"] == "ACTIVE"

    r = _exam(client, auth, 10).json()
    assert (r["score"], r["attemptNumber"], r["recordedScore"]) == (100, 3, 60)
    assert (r["bestStars"], r["nextCourseUnlocked"]) == (3, False)


def test_exam_stars_fixed_after_first_pass(
    client: TestClient, auth: dict[str, str]
) -> None:
    _finish_units_1_to_4(client, auth, 10)
    assert _exam(client, auth, 8).json()["bestStars"] == 2
    r = _exam(client, auth, 10).json()
    assert (r["stars"], r["bestStars"]) == (3, 2)  # a better retake changes nothing


def test_exam_guards(client: TestClient, auth: dict[str, str], fake_db: FakeDB) -> None:
    _finish_units_1_to_4(client, auth, 10)
    r = client.post("/courses/10/levels/5/exam", headers=auth, json={"answers": [0, 1]})
    assert r.status_code == 422 and r.json()["field"] == "answers"
    r = client.post("/courses/10/levels/3/exam", headers=auth, json={"answers": []})
    assert r.status_code == 400 and r.json()["detail"] == "Level ini bukan ujian"
    r = client.post(
        "/courses/10/levels/5/complete", headers=auth, json={"correctCount": 10}
    )
    assert r.status_code == 400
    assert fake_db.exams == {}  # nothing recorded by the rejected calls


def test_sync_rejects_exam_events(client: TestClient, auth: dict[str, str]) -> None:
    _finish_units_1_to_4(client, auth, 10)
    ev = {
        "type": "LEVEL_COMPLETE", "clientId": "7f1d3f5e-1111-4111-8111-000000000001",
        "playedAt": "2026-12-02T09:00:00+07:00", "courseId": 10, "levelId": 5,
        "correctCount": 10,
    }  # fmt: skip
    res = client.post("/sync", headers=auth, json={"events": [ev]}).json()["results"][0]
    assert res["status"] == "REJECTED"
    assert res["detail"] == "Ujian butuh koneksi internet, jadi tidak bisa disinkronkan"


# ----------------------------------------------------------- /content filter


def test_content_is_per_level_and_hides_exam_keys(
    client: TestClient, auth: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Any] = []
    quiz = {
        "question": "Q", "options": [{"text": "a", "correct": True}],
        "explanation": "x", "feedbackCorrect": "y", "feedbackWrong": "z",
    }  # fmt: skip

    async def content(level: str | None) -> ContentRows:
        asked.append(level)
        course = SimpleNamespace(
            id=10, number=1, title="T", unit_number=1, unit_label="BAB 1",
            education_level=level, objectives=[], legal_basis=[],
        )  # fmt: skip
        levels = [
            SimpleNamespace(
                course_id=10, position=p, type="PRACTICE", title="L", unit_kind=k
            )
            for p, k in ((3, "QUIZ"), (5, "EXAM"))
        ]
        steps = [
            SimpleNamespace(
                course_id=10,
                level_position=p,
                position=1,
                kind="QUIZ",
                mode_label="KUIS",
                title=None,
                mascot_message=None,
                content=quiz,
            )
            for p in (3, 5)
        ]
        return ContentRows([course], levels, steps, [])  # type: ignore[arg-type]

    monkeypatch.setattr(game_repository, "content", content)
    body = client.get("/content", headers=auth).json()
    assert asked == ["SD"]
    unit3, exam = body["courses"][0]["levels"]
    assert unit3["steps"][0]["content"] == quiz  # unit 3 keeps answers for offline play
    assert exam["unitKind"] == "EXAM"
    assert exam["steps"][0]["content"] == {"question": "Q", "options": [{"text": "a"}]}


# ------------------------------------------------------------ admin validation


def _drag(**over: Any) -> dict[str, Any]:
    zone = {"label": "", "y": 0.38, "w": 0.2, "h": 0.42, "reaction": "CAR_HONK"}
    content = {
        "question": "Tarik Rina ke tempat aman!",
        "scene": "CROSSING_STREET",
        "item": {"id": "rina", "label": "Rina", "startX": 0.2, "startY": 0.36},
        "zones": [
            {**zone, "id": "kiri", "x": 0.0, "correct": False},
            {**zone, "id": "zebra", "x": 0.4, "correct": True, "reaction": "SAFE_CROSS",
             "label": "Zebra cross"},
        ],
        "feedbackCorrect": "Benar!",
        "feedbackWrong": "Hati-hati!",
    }  # fmt: skip
    content.update(over)
    return {"kind": "DRAG", "content": content}


def _err(step: dict[str, Any]) -> tuple[str | None, str]:
    with pytest.raises(AppError) as e:
        admin_service.validate_step(StepIn(**step), "steps.0")
    return e.value.field, e.value.detail


def test_drag_valid_and_normalized() -> None:
    data = admin_service.validate_step(StepIn(**_drag(extra="x")), "steps.0")
    assert data.mode_label == "MODE MAIN" and "extra" not in data.content
    assert data.content["zones"][1]["correct"] is True


@pytest.mark.parametrize(
    ("over", "field", "detail"),
    [
        ({"scene": "BEACH"}, "steps.0.content.scene", "Adegan tidak dikenal"),
        ({"zones": []}, "steps.0.content.zones", "Zona harus berisi 2-4 item"),
    ],
)
def test_drag_rejects(over: dict[str, Any], field: str, detail: str) -> None:
    assert _err(_drag(**over)) == (field, detail)


def test_drag_zone_rules() -> None:
    base = _drag()["content"]
    two_right = [dict(z, correct=True) for z in base["zones"]]
    assert _err(_drag(zones=two_right)) == (
        "steps.0.content.zones", "Harus ada tepat 1 zona yang benar",
    )  # fmt: skip
    outside = [base["zones"][0], dict(base["zones"][1], x=0.9)]
    assert _err(_drag(zones=outside))[1] == "Zona harus berada di dalam adegan"
    bad_reaction = [base["zones"][0], dict(base["zones"][1], reaction="BOOM")]
    assert _err(_drag(zones=bad_reaction))[1] == "Reaksi tidak dikenal"
    same_id = [base["zones"][0], dict(base["zones"][1], id="kiri")]
    assert _err(_drag(zones=same_id))[1] == "ID zona tidak boleh dobel"
    bad_item = dict(base["item"], startX=True)
    assert _err(_drag(item=bad_item))[0] == "steps.0.content.item.startX"


def test_image_case_and_quiz_extras() -> None:
    img = {
        "kind": "IMAGE",
        "content": {"imageUrl": "http://x/a.png", "caption": "c", "alt": "a"},
    }
    assert _err(img)[1] == "URL gambar harus diawali https://"
    case = {"kind": "CASE", "content": {"story": "s", "analysis": [], "solution": "x"}}
    assert _err(case)[0] == "steps.0.content.analysis"
    quiz = {
        "kind": "QUIZ",
        "content": {
            "question": "Q", "category": "ANALYSIS", "explanation": "E",
            "imageUrl": "https://res.cloudinary.com/x.png",
            "options": [{"text": str(i), "correct": i == 0} for i in range(4)],
            "feedbackCorrect": "b", "feedbackWrong": "s",
        },
    }  # fmt: skip
    data = admin_service.validate_step(StepIn(**quiz), "steps.0", "EXAM")
    assert data.mode_label == "ANALISIS"
    assert {"category", "explanation", "imageUrl"} <= set(data.content)
    assert _err({**quiz, "content": {**quiz["content"], "category": "HARD"}})[1] == (
        "Kategori soal tidak dikenal"
    )


def test_unit_structure_rules() -> None:
    read = StepIn(kind="READ", content={"paragraphs": ["a"]})
    quiz = StepIn(
        kind="QUIZ",
        content={
            "question": "Q", "options": [{"text": str(i), "correct": i == 0} for i in range(4)],
            "feedbackCorrect": "b", "feedbackWrong": "s",
        },
    )  # fmt: skip
    admin_service.validate_steps("PRACTICE", [quiz] * 10, "EXAM")
    with pytest.raises(AppError, match="tepat 10 soal QUIZ"):
        admin_service.validate_steps("PRACTICE", [quiz] * 3, "EXAM")
    with pytest.raises(AppError, match="minimal 1 langkah IMAGE"):
        admin_service.validate_steps("LESSON", [read], "ILLUSTRATED")
    with pytest.raises(AppError, match="tanpa kuis"):
        admin_service.validate_steps("LESSON", [read, quiz], "INTRO")
    assert admin_service._type_for(None, "EXAM") == "PRACTICE"
    with pytest.raises(AppError) as e:
        admin_service._type_for("LESSON", "QUIZ")
    assert e.value.field == "type"
