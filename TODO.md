# TODO

The design and its reasons are in `docs/gamification.md` (decided 2026-12-02). The backend part of the gamification MVP, the SPOT game and offline-first support were built on 2026-12-02 and pass the tests and the smoke test against a local Postgres. The contract is in `CLAUDE.md` and `docs/android-handover.md`.

## 0. Before the demo (next week)

- [ ] Legal check of the 12 Judge case drafts and the SPOT explanations in `db/seed.sql` (Part 1).
- [ ] Android: stars on the level map and result screen (mirror `game_rules.level_stars`), tokens on Home, the leaderboard screen, Judge Mode (verdict, reasoning, offline verdict-only), the `STREET` scene for SPOT, and the offline queue with `GET /content` + `POST /sync`. See `docs/android-handover.md`.
- [ ] Android: the app needs a retry flow for LESSON quizzes, so `attempts` can be more than 1 (the 2-star rule).
- [x] Production DB: migrated to `0003`, seeded, lessons re-ingested (2026-12-02).
- [ ] `vercel --prod`, then `scripts/smoke_test.py` and `scripts/stress_judge.py` against Vercel, then re-seed.
- [ ] Rehearse the demo script in `docs/gamification.md` against Vercel. Re-seed on the morning of the demo.

## 1. Gamification MVP (backend done 2026-12-02)

- [x] Migration `0003`: `level_completions.stars` / `stars_updated_at`, `judge_cases`, `judge_attempts`, `ai_token_usage`, `sync_events`, RLS on every new table.
- [x] Stars computed on the server, best kept; `stars` per level and course; hint cap; legacy `correct` still accepted.
- [x] Token Hakim: `2 + min(streak, 5)`, atomic spend, refund when Gemini fails, 403 `field: "tokens"` when out.
- [x] Leaderboard: top 20 + own rank, first name + initial, tie-break by when the total was reached.
- [x] Judge Mode: unlock after the course, verdict graded without AI, reasoning graded by Gemini (structured JSON, rubric, child text as data, safety rules), verdict-only offline mode.
- [x] Seed: SPOT level, 12 Judge drafts, Budi with course 2 done and 18 stars, 8 fictional learners.
- [x] Tests (`tests/test_game_rules.py`, `tests/test_game.py`), smoke test, `scripts/stress_judge.py`.
- [x] Offline first: `GET /content` (ETag/304), `POST /sync` (client-id dedupe, played-at order, minutes dated to the WIB day played).
- [x] SPOT step kind: validation, `/admin/meta` scenes, admin website form and preview.

## 2. After the demo (roadmap)

- [ ] Hints: the tutor `HINT` mode (see "Next" in `CLAUDE.md`) costs 1 token and caps the level at 2 stars (`hintsUsed` is already accepted).
- [ ] Admin UI for Judge cases (today they are seed-only), plus Gemini-drafted cases that need admin approval.
- [ ] More SPOT scenes (e.g. `CLASSROOM` for course 2) and more game kinds: sort into Boleh / Tidak boleh, match pairs, put steps in order.
- [ ] Rate-limit Tanya Legaloo chat per user or IP (it stays free).
- [ ] Kasus Hari Ini (daily case from finished courses).
- [ ] More Judge formats: who broke the rule, which rule, fair consequence, find the evidence.
- [ ] `quiz_attempts` table, mistakes coming back, Latihan Harian, streak repair.
- [ ] Question pools for PRACTICE levels (the admin validator must allow more than 3 challenges, and the app draws 3).
- [ ] Shuffle quiz options in the app.
- [ ] Let users hide themselves from the leaderboard.
- [ ] Harden stars against fake client reports, if needed.
- [ ] Prune old `sync_events` rows (e.g. older than 30 days) if the table grows.
- [ ] Check real Gemini paid pricing for the monetization slide.
