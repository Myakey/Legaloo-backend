"""Every row of the star table in docs/gamification.md, the token allowance and
leaderboard names."""

import pytest

from legaloo.services import game_rules as g


@pytest.mark.parametrize(
    ("attempts", "hints", "stars"),
    [(1, 0, 3), (2, 0, 2), (3, 0, 1), (9, 0, 1), (1, 1, 2), (2, 1, 2), (3, 2, 1)],
)
def test_lesson_stars(attempts: int, hints: int, stars: int) -> None:
    assert g.level_stars("LESSON", 1, attempts=attempts, hints_used=hints) == stars


@pytest.mark.parametrize(
    ("right", "hints", "stars"),
    [(3, 0, 3), (2, 0, 2), (1, 0, 1), (0, 0, 1), (3, 1, 2), (7, 0, 3), (-1, 0, 1)],
)
def test_practice_stars(right: int, hints: int, stars: int) -> None:
    got = g.level_stars("PRACTICE", 3, correct_count=right, hints_used=hints)
    assert got == stars


def test_legacy_correct_flag() -> None:
    assert g.level_stars("LESSON", 1, correct=True) == 3
    assert g.level_stars("LESSON", 1, correct=False) == 1
    assert g.level_stars("PRACTICE", 3, correct=False) == 1
    assert g.level_stars("PRACTICE", 3) == 3  # nothing sent: old default, correct
    assert g.level_stars("LESSON", 1, correct=True, hints_used=1) == 2


@pytest.mark.parametrize(
    ("verdict", "covered", "stars"),
    [(True, 3, 3), (True, 2, 2), (True, 1, 2), (True, 0, 1), (False, 3, 1)],
)
def test_judge_stars(verdict: bool, covered: int, stars: int) -> None:
    assert g.judge_stars(verdict, covered, 3) == stars


def test_judge_verdict_only_caps_at_one() -> None:
    assert g.judge_verdict_only_stars(True) == 1
    assert g.judge_verdict_only_stars(False) == 0


@pytest.mark.parametrize(
    ("streak", "tokens"), [(0, 2), (1, 3), (5, 7), (7, 7), (-1, 2)]
)
def test_tokens_max(streak: int, tokens: int) -> None:
    assert g.tokens_max(streak) == tokens


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Budi Santoso", "Budi S."),
        ("Siti Nur Rahmawati", "Siti R."),
        ("Ucok", "Ucok"),
        ("  ", "Pelajar"),
        ("ayu lestari", "ayu L."),
    ],
)
def test_display_name(name: str, shown: str) -> None:
    assert g.display_name(name) == shown
