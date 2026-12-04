"""Gamification rules as pure functions (docs/gamification.md). No I/O here, so
every row of the rule tables is unit-tested in tests/test_game_rules.py.

The Android app mirrors star_count() to show stars instantly while offline. The
server recomputes on sync and its number is the one that is stored.
"""

import math

# Step kinds that are graded (count as a "question" for stars).
GRADED_KINDS = ("QUIZ", "SPOT", "DRAG")

# 5-unit chapters (levels.unit_kind). Only the unit 3 quiz, a PRACTICE level
# ("Praktik", games, added 2026-12-04) and the unit 5 exam give stars; the
# reading units just complete.
UNIT_KINDS = ("INTRO", "ILLUSTRATED", "QUIZ", "ADVANCED", "PRACTICE", "EXAM")
STARLESS_UNITS = ("INTRO", "ILLUSTRATED", "ADVANCED")

EXAM_PASSING_SCORE = 70  # KKM: unlocks the next chapter

MAX_STARS = 3
HINT_CAP = 2  # using any hint caps a level at 2 stars

# Coins (app team's update, 2026-12-04; mirrors CoinRules in the app's
# data/Gamification.kt). Only stars above the best already paid earn coins.
COINS_PER_STAR = 10
WEEKLY_STREAK_MAX = 5

TOKENS_BASE = 2  # free Token Hakim per day, for everyone
TOKENS_STREAK_BONUS_MAX = 5  # +1 per streak day, up to +5


def level_stars(
    level_type: str,
    total_questions: int,
    *,
    attempts: int | None = None,
    correct_count: int | None = None,
    hints_used: int = 0,
    correct: bool | None = None,
    unit_kind: str | None = None,
) -> int:
    """Stars for one play of a level (not an exam: see exam_stars).

    Units 1, 2 and 4 of a chapter give no stars (they only complete). The unit 3
    quiz uses the PRACTICE rule. Content without a unit kind uses the rules below,
    where finishing always clears a level (>= 1 star).

    LESSON (1 graded step): 3 on the 1st try, 2 on the 2nd, 1 after more tries.
    PRACTICE (n graded steps): all correct 3, at least 2/3 correct 2, else 1.
    Older app versions only send `correct`: True counts as 3, False as 1.
    `total_questions` comes from the server's own count of graded steps.
    """
    if unit_kind in STARLESS_UNITS:
        return 0
    if level_type == "LESSON" and attempts is not None:
        stars = 3 if attempts <= 1 else 2 if attempts == 2 else 1
    elif level_type == "PRACTICE" and correct_count is not None and total_questions > 0:
        right = max(0, min(correct_count, total_questions))
        if right == total_questions:
            stars = 3
        elif right * 3 >= total_questions * 2:
            stars = 2
        else:
            stars = 1
    else:
        stars = 3 if correct is not False else 1
    if hints_used > 0:
        stars = min(stars, HINT_CAP)
    return stars


def exam_score(correct: int, total: int) -> int:
    """0-100. With the standard 10 questions this is correct x 10."""
    return round(100 * correct / total) if total > 0 else 0


def exam_stars(score: int) -> int:
    """Stars for a chapter exam, from the first attempt that passed."""
    if score >= 90:
        return 3
    if score >= 80:
        return 2
    return 1 if score >= EXAM_PASSING_SCORE else 0


def gives_stars(unit_kind: str | None) -> bool:
    return unit_kind not in STARLESS_UNITS


def judge_stars(verdict_correct: bool, points_covered: int, total_points: int) -> int:
    """A graded Judge answer (verdict + reasoning).

    Right verdict and every key point 3, right verdict and some points 2,
    wrong verdict or no points 1.
    """
    if not verdict_correct or points_covered <= 0:
        return 1
    return 3 if points_covered >= total_points else 2


def judge_verdict_only_stars(verdict_correct: bool) -> int:
    """Offline mode, or AI grading unavailable: stars without the reasoning cap at 1."""
    return 1 if verdict_correct else 0


def weekly_streak(streak_count: int, iso_weekday: int) -> int:
    """Streak days counted since Monday (WIB), so it resets every Monday, max 5.

    `streak_count` is the /me/progress streak after the current play was
    recorded; `iso_weekday` is today's WIB day, Monday = 1 .. Sunday = 7.
    """
    return max(0, min(streak_count, iso_weekday, WEEKLY_STREAK_MAX))


def coin_multiplier(weekly: int) -> float:
    """x2 from the 5th streak day of the week, x1.5 from the 3rd, else x1."""
    if weekly >= 5:
        return 2.0
    if weekly >= 3:
        return 1.5
    return 1.0


def coins_for(previous_best: int, new_best: int, weekly: int) -> int:
    """Coins for raising a source's best from `previous_best` to `new_best`.

    Rounded half up; with 10 coins per star and x1.5 there is never a fraction,
    but floor(x + 0.5) keeps it right if the numbers change (Python's round()
    rounds half to even).
    """
    gained = max(0, new_best - previous_best)
    return math.floor(gained * COINS_PER_STAR * coin_multiplier(weekly) + 0.5)


def tokens_max(streak: int) -> int:
    return TOKENS_BASE + min(max(streak, 0), TOKENS_STREAK_BONUS_MAX)


def display_name(full_name: str) -> str:
    """'Budi Santoso' -> 'Budi S.'; a single name stays as it is. Never the email."""
    parts = full_name.split()
    if not parts:
        return "Pelajar"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0].upper()}."
