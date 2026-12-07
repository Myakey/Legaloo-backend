# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Legaloo backend. It is the server for the **Legaloo Android app**, a Duolingo-style app that teaches basic Indonesian law to young learners through short levels, a daily study goal and a weekly streak. The app lives in a separate repo (`C:\Users\golde\AndroidStudioProjects\Legaloo`, Kotlin + Jetpack Compose, package `org.ambatujudge.legaloo`). This repo (FastAPI, developed in WSL) has three jobs:

1. **"Tanya Legaloo" chat**: a RAG service that answers legal questions in Bahasa Indonesia. Retrieval and prompt assembly run here. Embeddings and generation are remote calls to the Google Gemini API (free tier, no credit card). Vectors live in Supabase Postgres with pgvector. Implemented.
2. **App data API**: accounts, courses/levels, lesson content and per-user progress. These replace the hard-coded `DummyData` in the app. Implemented. The full contract is under "App contract".
3. **Admin API** (`/admin/*`) and **admin website** (`/admin-ui`): content authoring (create, edit, reorder and delete courses, levels and steps). Implemented. See "Admin contract". The website is one static page, `src/legaloo/static/admin.html` (plain HTML + JS, no build step), served by FastAPI on the same origin as the API, so it deploys with `vercel --prod` and needs no CORS.

It deploys to Vercel as a Python serverless function. Supabase is used **only as Postgres**. The backend talks to it through SQLAlchemy 2.0 (async, asyncpg driver) with `DATABASE_URL`, and the schema is managed with Alembic. No Supabase Auth, no supabase-py, no PostgREST.

## Status (2026-12-01)

The demo backend (auth, courses, progress, lessons, complete, errors, chat corpus, tests) is done. On 2026-12-01 these were added and verified against a local Postgres+pgvector (`pgserver`), because the Supabase project was paused:

- **Chat fixes.** `gemini-2.5-flash` is retired (404), so the default is now `gemini-3.5-flash-lite`, with fallback models tried in order on 503/404/429/timeout. Retrieval drops chunks below `MIN_SCORE` (0.65). The prompt forbids markdown, keeps the bot on law topics, and has child-safety rules.
- **Admin API** with `users.role` (migration `0002`), `scripts/make_admin.py`, and the admin website at `/admin-ui` (chosen over a separate Next.js app for the presentation: one URL, one deploy, no CORS).
- **Scripts.** `scripts/smoke_test.py` (the "done when" list below) and `scripts/smoke_admin.py`.

**Production (done 2026-12-01):** Supabase restored and migrated to `0002`, seeded, lessons ingested (32 rows), deployed. Both smoke scripts pass against https://legaloo-backend.vercel.app. Admin account `admin@legaloo.id` (demo password, change it after the presentation). The admin website is at `/admin-ui`. Re-seed on the morning of the demo, and only Part 2 once real admin edits exist.

**Gamification + offline first (built 2026-12-02, verified locally against `pgserver`; production Supabase migrated to `0003`, seeded and re-ingested (34 rows) on 2026-12-02, smoke test passed with the new code against it; Vercel deploy still pending):** migration `0003`; stars computed on the server (1–3, best kept); Token Hakim (2/day + 1 per streak day, max +5); global star leaderboard; Judge Mode with 12 draft cases (3 per course, legal check still needed) and a verdict-only "offline mode"; the `SPOT` (spot-the-difference) game step; and offline-first support (`GET /content` bundle with ETag, `POST /sync` with client ids). `scripts/smoke_test.py` (27 checks) and `scripts/stress_judge.py` pass locally. Rules and reasons: `docs/gamification.md`. Remaining tasks: `TODO.md`. The Android side must implement stars, the SPOT scene, the offline queue and Judge Mode (`docs/android-handover.md`). Dropped: cosmetics, the weekly story, seasonal events, the weekly leaderboard.

Remaining to ship: `vercel --prod`, then the smoke test against Vercel and a re-seed. Until the deploy, the old code serves a DB it doesn't fully know: course 4 level 4 (SPOT) returns 500, and completions get 0 stars. Re-seeding removed the levels of an admin test course 5 ("Budak Manusia", not fit for children); its rows are backed up in `../backups/prod-extra-courses-2026-12-02.json`. Note: Part 1 of the seed also rewrites course 4 and the Judge cases.

**Jenjang + the 5-unit curriculum (built 2026-12-02; production backed up to `../backups/prod-before-0004-2026-12-02.dump`, migrated to `0004`, seeded and re-ingested (171 rows) on 2026-12-02, smoke test passed with the new code against it; Vercel deploy pending, and until then the deployed old code serves a DB it doesn't understand):** migration `0004`. Accounts pick SD/SMP/SMA at registration (immutable; DB trigger). The content is now the module's curriculum (`db/materi-seed.json`: SD 5, SMP 6, SMA 8 chapters × 5 units, 95 Cloudinary images), loaded by `scripts/seed_materi.py`. The old courses 1–4 are archived (`is_active = false`), not deleted. Units: INTRO / ILLUSTRATED / QUIZ / ADVANCED / EXAM. New step kinds IMAGE, CASE, DRAG. Chapter exams are graded by the server (`POST .../exam`, KKM 70, recorded score = first attempt). Chapter n+1 opens once chapter n is completed. Judge cases were moved onto SD bab 1–4 and SMP bab 3. Full app-side contract: `docs/android-handover.md` ("Jenjang and the 5-unit curriculum"). Production steps: back up, `alembic upgrade head`, `seed_materi.py`, `psql -f db/seed.sql`, `ingest_lessons.py`, then deploy straight away (the old code can't render IMAGE/CASE steps and doesn't know about jenjang).

**Coins, border shop, bio and the PRACTICE level (built 2026-12-04 from the app team's update in `temps/gamifikasi/`, verified locally against `pgserver`; production backed up to `../backups/prod-before-0005-2026-12-04.dump`, migrated to `0005`, seeded and re-ingested (173 rows) on 2026-12-04, smoke test passed with the new code against it except "leaderboard before" (a real account, 11 stars, now ranks above Budi); Vercel deploy pending, and until then the deployed old code 500s on SD bab 1's PRACTICE level):** migration `0005` (`border_catalog` seeded with the app's 6 borders, `user_wallet`, `user_borders`, `star_payouts`, `coin_ledger`, all RLS on; `PRACTICE` in `levels_unit_kind_check`). Coins = new stars above the best already paid × 10 × the weekly streak multiplier (`game_rules.coins_for`), paid in the same transaction as the stars by `wallet_service.pay_stars` from `/complete`, `/exam`, Judge and `/sync`. New endpoints `GET /me/wallet`, `PATCH /me/profile`, `POST /me/wallet/import`, `GET /store/borders`, `POST /store/borders/{id}/buy`, plus admin `GET/PATCH /admin/borders` and `GET /admin/coins?email=` with Bingkai and Koin pages in `/admin-ui`. Data migration (part 6 of the prompt, the recommended option, **confirm with the app team before deploying**): the first wallet access pays 10 coins per star already earned, no multiplier; phone coins and borders are not imported, the bio can be (once). SD bab 1 gets the PRACTICE level "Ayo Praktik Aturan!" at position 5 (`db/practice-levels/sd-bab1.json`), the exam moves to 6; `seed_materi.py` moves existing levels by unit kind first, so exam attempts and completions follow the exam. A chapter is open once the previous one is complete **or its exam is passed** (so learners who passed bab 1's exam before the change aren't locked out). DRAG scene `CLASSROOM`, reactions `DROP_IN` and `MESSY`. App side: `docs/android-update-2026-12-04.md` (one file with everything the app must change, incl. `/chat` now needing a login). Production steps: back up, `alembic upgrade head`, `seed_materi.py`, Part 2 of `db/seed.sql` (or all of it before real admin edits), `ingest_lessons.py`, then deploy right away (the old code doesn't know unit kind PRACTICE and would 500 on it). Then tell the app team to set `GamificationApi.ENABLED = true` and delete `LocalLevels.kt`.

**Next after that (planned, not started):** the tutor features. `HINT` will cost 1 Token Hakim and cap the level at 2 stars. `POST /chat` gains `mode` (`ASK | HINT | EXPLAIN_WRONG | SIMPLER`) and `context` (`courseId, levelId, stepPosition, chosenOption`). Lesson-moment modes load the exact step from `lesson_steps` instead of using RAG. Then build a law corpus (hand-checked Pasal in a committed `db/law_corpus.jsonl`) for `ASK`. Agree the contract with the Android side first.

Account deletion (`DELETE /me`) was added 2026-12-07 (tested locally; not deployed yet). Out of scope for now: password reset, editing the name, email or daily goal (the bio and border are editable since 2026-12-04), real PDF ingestion, more game step kinds beyond `SPOT` (they need Android support first; see "Adding a step kind").

**Done when** `uv run python scripts/smoke_test.py <base-url>` passes locally and against Vercel. Since the jenjang change it checks: login with jenjang SD, register requires and locks the jenjang, Budi's progress (bab 3 `103`, unit 3, 10 stars, 7/7 tokens), SD chapters only, chapter locking (403 with the KKM message), another jenjang's course 404, an IMAGE step whose Cloudinary URL loads, the DRAG step, the SD bab 1 practice level (6 units, CLASSROOM DRAG), the wallet (100 coins from the 10 seeded stars), coins for completing 103/3, the border shop and profile, the exam (answers hidden, `/complete` refused, a retake changes nothing), Judge, the leaderboard, `/content` (no exam answers, 304) and `/sync` (exam events rejected). The original curl checks below are from the old curriculum and no longer match the seed (course ids are now 101…):

```sh
curl -s -X POST $B/auth/login -H 'content-type: application/json' -d '{"email":"budi@legaloo.id","password":"legaloo123"}'   # -> token + user Budi Santoso
T=<token>
curl -s $B/me/progress -H "authorization: Bearer $T"     # streakCount 7, minutesStudied 6, dailyGoalMinutes 10, currentCourseId 1, currentUnitNumber 2
curl -s $B/courses -H "authorization: Bearer $T"         # course 1: levels 1-2 COMPLETED, 3 ACTIVE, progress 0.4, isCurrent true
curl -s $B/courses/1/levels/4/lesson -H "authorization: Bearer $T"   # 403 "Selesaikan level sebelumnya dulu ya!"
curl -s $B/courses/1/levels/3/lesson -H "authorization: Bearer $T"   # READ + QUIZ steps
curl -s -X POST $B/courses/1/levels/3/complete -H "authorization: Bearer $T" -H 'content-type: application/json' -d '{"correct":true,"minutesSpent":4}'   # level 3 COMPLETED, 4 ACTIVE
curl -s $B/me/progress -H "authorization: Bearer $T"     # minutesStudied 10, streakCount 8 (today's goal now met)
curl -s -X POST $B/auth/login -H 'content-type: application/json' -d '{"email":"budi@legaloo.id","password":"salah123"}'   # 401 "Email atau kata sandi salah"
curl -N -X POST $B/chat -H 'content-type: application/json' -d '{"query":"Apakah penumpang motor wajib pakai helm?","voice_mode":false}'   # streams an answer
```

Seeding order: `uv run alembic upgrade head` → `uv run python scripts/seed_materi.py` (the curriculum; `--dry-run` validates only) → `psql -f db/seed.sql` (Judge cases + demo accounts) → `uv run --group ingest python scripts/ingest_lessons.py`. Re-run `db/seed.sql` after testing and again on the morning of a demo. It resets the demo accounts and dates their progress relative to today (WIB). **Careful once admins author content:** `seed_materi.py` rebuilds the seeded chapters (ids 101–308) and wipes admin edits to them (admin-made courses are kept and numbered after them), and Part 1 of `seed.sql` rewrites the Judge cases. After that point, run only Part 2 of `seed.sql` (demo users).

## Commands

Tooling is `uv` (Python 3.12, src layout, package name `legaloo`).

```sh
uv sync                                          # install runtime + dev deps
uv run uvicorn legaloo.main:app --reload --host 0.0.0.0 --port 8000   # dev server; OpenAPI docs at /docs
uv run pytest                                    # all tests
uv run pytest tests/test_health.py::test_health  # single test
uv run ruff check .                              # lint
uv run ruff format .                             # format
uv run --group ingest python scripts/ingest.py ./corpus   # offline ingestion (still a stub)
uv run --group ingest python scripts/ingest_lessons.py   # embed READ paragraphs into documents (idempotent)
uv run python scripts/smoke_test.py [base-url]   # end-to-end check; changes Budi's progress, reseed after
uv run python scripts/smoke_admin.py <email> <pw> [base-url]   # admin end-to-end; cleans up after itself
uv run python scripts/stress_chat.py [base-url] [case ...]   # adversarial chat test (injection, child safety, voice numbers); ~3 min, real Gemini calls
uv run python scripts/stress_judge.py [base-url]   # adversarial Judge grading (injection, off-topic, distress); real Gemini, spends 4 of Budi's tokens
uv run python scripts/make_admin.py <email> [--revoke]          # promote an existing account to ADMIN
uv run python scripts/upload_images.py [--dry-run] [--force]    # upload temps/ilustrasi PNGs to Cloudinary, writes db/illustrations.json
uv run python scripts/seed_materi.py [--dry-run]                # load db/materi-seed.json (the 5-unit curriculum) into the DB
uv run alembic upgrade head                      # apply migrations (local only)
uv run alembic revision --autogenerate -m "..."  # new migration from db/models.py
vercel                                           # deploy
```

**Testing without Supabase:** `pgserver` (pip) runs a throwaway Postgres with pgvector, no Docker or root needed: `uv run --no-project --with pgserver python -c "import pgserver; print(pgserver.get_server('/tmp/pg', cleanup_mode=None).get_uri())"`. Export that URI as `DATABASE_URL` (env vars override `.env`), then run alembic, `psql -f db/seed.sql` and the smoke scripts against it.

Configuration comes from `.env` (copy `.env.example`) and is read by `core/config.py` through pydantic-settings. `DATABASE_URL` and `GEMINI_API_KEY` must be set before `/chat` will work. `/health` needs neither. New settings go in `core/config.py` **and** `.env.example`.

### Reaching the dev server from the Android app

- `--host 0.0.0.0` is required. Without it uvicorn listens only on WSL's loopback.
- Android emulator → host machine is `http://10.0.2.2:8000`. WSL2 forwards Windows `localhost` to WSL, so this normally reaches uvicorn running in WSL. If it doesn't, use the WSL IP (`hostname -I`) or set up `netsh interface portproxy`.
- Physical device over USB: `adb reverse tcp:8000 tcp:8000`, then use `http://localhost:8000` in the app.
- The app does not have networking set up yet. It needs `<uses-permission android:name="android.permission.INTERNET" />`, and plain-HTTP dev URLs need a debug-only `networkSecurityConfig` that allows cleartext. Production uses the HTTPS Vercel URL.

## Architecture

Layering: `api/routes` → `services` → `repositories` → `db`. `schemas/` holds the Pydantic models shared across layers (`ChatRequest`, `Chunk`). Routes stay thin: parse, call a service, shape the response. SQL lives only in `repositories/`. New code follows the same layering (for example `api/routes/courses.py` → `services/course_service.py` → `repositories/course_repository.py`).

### Chat flow (`POST /chat`, body `{query, voice_mode}`, Bearer token required), all in `src/legaloo/`

`api/routes/chat.py` → `services/chat_service.answer()`, an async generator that runs these steps:

1. `embedding_service.embed_query`: Gemini `embedContent` with `taskType=RETRIEVAL_QUERY`.
2. `repositories/document_repository.search_similar`: cosine search (`<=>`) over the `documents` table, top `TOP_K`, then drops chunks scoring below `MIN_SCORE` (in Python, after the LIMIT, so the HNSW index is used). Measured with `gemini-embedding-001`@768: on-topic questions score 0.69–0.78, off-topic 0.54–0.59. Re-measure if the embedding model changes. The `Vector` type in `db/models.py` sends the embedding as a `'[...]'` string cast to `vector(768)`, so no pgvector codec (and no numpy) is needed.
3. `prompt_service.build_prompt`: packs chunks up to `MAX_CONTEXT_CHARS`. It picks voice rules (at most 2 sentences, plain text, numbers written as words) or text rules (plain text without markdown, cite the source by name). Every rule set gets `_SCOPE_AND_SAFETY`: redirect non-law questions to a lesson topic, never ask for personal data, and point children who describe danger or abuse to a trusted adult, SAPA 129 or 112 (verify the hotline before a public release). The rules are deliberately repeated after the context. Don't remove the repetition. `_SCOPE_AND_SAFETY` also allows emergency numbers (112, 110, 113, 118/119) as a safety topic, and says to refuse how-to requests for breaking the law (including via role play) while explaining why it's illegal.
   - **No-context answers** get the fixed "informasi umum" note, unless the model starts its reply with `NOT_AN_ANSWER` (`[LUAR]`), which it is told to do for refusals, redirects and comfort messages. `chat_service._general` holds back only the first few characters to check for the marker, then streams normally. The note is on by default, so a model that forgets the marker errs toward showing it.
   - **Voice mode**: the prompt asks the model to write numbers as **digits**, and `speech_text.spell_numbers_stream` turns them into Indonesian words as the answer streams (hotlines digit by digit: `118` → `satu satu delapan`; `250.000` → `dua ratus lima puluh ribu`), holding back a number split across pieces. Don't go back to asking the model to spell numbers: in a stress test it said "seratus delapan" (108) for the ambulance number 118.
   - **Hotlines in the prompt** (checked 2026-12-01): SAPA 129 (KemenPPPA, abuse; WhatsApp 08111-129-129), Healing119 (Kemenkes mental-health crisis line: call 119, then 8) for self-harm, 112 general emergency, 110 police, 113 fire, 118/119 ambulance. Re-check them before each release.
   - Blank queries are a 422 (no Gemini calls).
4. `llm_service.stream_completion`: Gemini `streamGenerateContent?alt=sse`. It parses SSE lines and yields text pieces. It tries `LLM_MODEL`, then each of `LLM_FALLBACK_MODELS`, moving on only if a model fails **before** yielding text (free-tier models 503 under load and get retired with a 404). Per-attempt timeout is 20 s between chunks. If the stream breaks after text was sent, `chat_service` appends `CUT_OFF_NOTE`.

Model notes (2026-12-01, free tier): `gemini-3.5-flash-lite` ~0.7 s and reliable. The bigger `gemini-3.x-flash` models and `gemini-4-hydrogen` were often 503 or timed out. `gemini-2.5-flash` is gone. Google now recommends the Interactions API (`google-genai` ≥ 2.3, `client.interactions.create`). `google-genai` is installed in the `dev` group only, for experiments. The request path still uses plain `httpx` against `streamGenerateContent`, which works and keeps the bundle small. Move to Interactions only after confirming its async streaming fits the route.

The route wraps the generator in a `StreamingResponse` (`text/plain; charset=utf-8`). It streams so voice clients can start TTS early, so keep the path streaming end to end: no buffering the full answer, no middleware that reads the body.

**Voice mode:** speech-to-text and text-to-speech run **on the device** (small quantized Indonesian models). The backend only receives and returns text. `voice_mode=true` only changes the prompt rules so the output is easy to speak. Never return markdown, URLs or digits in voice mode.

**Client side:** the Android client should read the response body incrementally (OkHttp `response.body.source()`, reading as bytes arrive), not with `.string()`. Keep the response format as plain text chunks unless the app is changed at the same time. If structured events are needed later (sources, errors mid-stream), move to SSE in both repos together.

### Serverless constraints (these drive several design choices)

- **Entrypoint**: Vercel loads `api/index.py`, a shim that adds `src/` to `sys.path` and re-exports `app`. New routers must be registered in `src/legaloo/main.py`.
- **Bundle size**: Vercel bundles everything reachable and does no tree-shaking. Keep heavy or local-only dependencies (PDF parsing, ML libs, dotenv) in the `ingest` dependency group, never in `[project].dependencies`. Nothing on the request path may import from `scripts/`. `vercel.json` excludes `scripts`, `tests`, `alembic`, `corpus`, `notebooks`, and `.venv` from the function. Alembic lives in the `dev` group.
- **Warm-instance reuse**: `core/http.client()` (a shared `httpx.AsyncClient`) and `db/session.get_engine()` (an async SQLAlchemy engine, pool of 4) are lazy module-level singletons. Reuse them instead of creating clients or connections per request. `get_settings()` is `lru_cache`d.
- **No local state**: instances are ephemeral and run in parallel. Don't keep sessions, progress or caches that must persist in memory or on disk. Everything durable goes in Postgres.
- **Supabase pooler**: when connecting through the Supabase transaction pooler (port 6543), asyncpg prepared statements break. The engine uses `db/session.POOLER_SAFE_CONNECT_ARGS` (both statement caches off, unique statement names). Keep them on any new engine, including Alembic's.
- Region is pinned to `sin1`, and the function has a 60s `maxDuration`. A chat answer must finish streaming within that limit.

### Database

The schema is defined by the SQLAlchemy models in `src/legaloo/db/models.py` and migrated with Alembic (`alembic/`, config in `alembic.ini`, URL taken from `DATABASE_URL`). Alembic is a dev dependency and runs locally only, never on Vercel.

- `alembic/versions/`: migrations. `0001` is the baseline, written idempotently so it also runs cleanly on a DB created by the old `schema.sql`. RLS is enabled with **no policies** on every table. The backend connects as `postgres` (bypasses RLS), and the public Supabase REST API can't read anything. Don't add policies, and never put the service-role key in the app. **Every new table needs `alter table ... enable row level security` in its migration** (autogenerate doesn't do this).

- `alembic/versions/0002`: `users.role` (`LEARNER | ADMIN`), and `ON UPDATE CASCADE` on the two FKs into `levels(course_id, position)` so admin renumbering moves steps and completions with their level. It finds the FKs by target, not by name.
- `alembic/versions/0003`: `level_completions.stars` / `stars_updated_at` (backfilled: correct → 3, else 1), `SPOT` in `lesson_steps_kind_check`, and the tables `judge_cases`, `judge_attempts`, `ai_token_usage`, `sync_events` (all with RLS on).
- `alembic/versions/0004`: `users.education_level` (+ `education_level_set_at`, trigger `trg_lock_education_level` makes it immutable once set); `courses.education_level`, `is_active`, `objectives`, `legal_basis`, and `number` unique per jenjang among active courses (partial index `courses_level_number`, replacing `courses_number_key`); `levels.unit_kind`; IMAGE/CASE/DRAG in `lesson_steps_kind_check`; table `exam_attempts` (RLS on). The exam's recorded score (attempt 1), pass flag and attempt count are computed from `exam_attempts`, not cached. A `level_completions` row on an EXAM level means passed.
- `alembic/versions/0005`: `border_catalog` (seeded, ids/prices = the app's `BorderCatalog`), `user_wallet` (coins ≥ 0, equipped border, bio ≤ 120), `user_borders`, `star_payouts` (stars already paid per `level:<courseId>:<position>` / `judge:<caseId>`), `coin_ledger` (`STARS | BUY_BORDER | MIGRATION`); `PRACTICE` unit kind. Its downgrade deletes PRACTICE levels and moves the later levels back up. Note: `star_payouts` keys use the level position, which an admin reorder doesn't rewrite; `pay_stars` also compares with the level's stored best, so a reorder can at worst under-pay.
- `scripts/seed_materi.py` + `db/materi-seed.json` + `db/illustrations.json` + `db/practice-levels/*.json`: the curriculum (19 chapters, 96 levels, 365 steps). `imagePath` → Cloudinary `imageUrl`; every level goes through the admin validators; `GAMES` swaps two unit-3 questions for a DRAG (SD bab 3) and a SPOT (SMP bab 6) game. Each practice-level file (the app team's format) is inserted before its chapter's EXAM; existing levels are moved by unit kind before the upsert. Archives old courses without a jenjang.
- `db/seed.sql`: 12 Judge cases (on SD 101–104 and SMP 203), 2 demo accounts (Budi SD with progress, stars and exam attempts; Siti SMP, fresh), and 8 fictional SD leaderboard learners (`@demo.legaloo.id`, password hash `!` so they can't log in). Re-runnable, but Part 1 overwrites the Judge cases (see Status).
- `db/queries.sql`: tested SQL for computing course/level states, the current course, the streak, the leaderboard and token spending.

Schema changes: edit `db/models.py`, run `uv run alembic revision --autogenerate -m "..."`, review the generated file (add RLS for new tables), then `uv run alembic upgrade head`. To get SQL for the Supabase editor instead, use `uv run alembic upgrade head --sql`. Prefer the session pooler (port 5432) or the direct connection for migrations.

Repositories use the ORM / Core expression API. The two big CTEs (course state, streak) stay as tested SQL from `db/queries.sql`, run with `text()`. Write bind params as `cast(:name as uuid)`, not `:name::uuid`, which `text()` misparses.

```mermaid
erDiagram
    users ||--o{ level_completions : completes
    users ||--o{ study_log : logs
    users ||--o{ judge_attempts : answers
    users ||--o{ ai_token_usage : spends
    users ||--o{ sync_events : syncs
    users ||--o{ exam_attempts : takes
    users ||--o| user_wallet : owns
    users ||--o{ user_borders : buys
    users ||--o{ star_payouts : "paid for"
    users ||--o{ coin_ledger : logs
    border_catalog ||--o{ user_borders : "sold as"
    levels ||--o{ exam_attempts : "exam of"
    courses ||--|{ levels : has
    courses ||--o{ judge_cases : has
    levels ||--|{ lesson_steps : contains
    levels ||--o{ level_completions : "completed in"
    judge_cases ||--o{ judge_attempts : "answered in"

    users {
        uuid id PK
        text name
        text email "unique on lower(email)"
        text password_hash "bcrypt"
        int daily_goal_minutes "default 10"
        text role "LEARNER | ADMIN"
        text education_level "SD | SMP | SMA, immutable once set"
        timestamptz created_at
    }
    courses {
        int id PK "stable 1..n"
        int number "unique per jenjang among active"
        text title
        int unit_number
        text unit_label
        text education_level "SD | SMP | SMA"
        bool is_active "false = archived"
        jsonb objectives
        jsonb legal_basis
    }
    levels {
        int course_id PK,FK
        int position PK "= LevelNode.id in the app"
        text type "LESSON | PRACTICE"
        text unit_kind "INTRO | ILLUSTRATED | QUIZ | ADVANCED | PRACTICE | EXAM"
        text title
    }
    lesson_steps {
        bigint id PK
        int course_id FK
        int level_position FK
        int position
        text kind "READ | EXAMPLES | QUIZ | SPOT | IMAGE | CASE | DRAG"
        text mode_label "derived from kind + unit"
        text title
        jsonb content
        text mascot_message
    }
    level_completions {
        uuid user_id PK,FK
        int course_id PK,FK
        int level_position PK,FK
        bool correct
        timestamptz completed_at
        smallint stars "best, 0-3"
        timestamptz stars_updated_at "leaderboard tie-break"
    }
    judge_cases {
        bigint id PK
        int course_id FK
        int position "unique per course"
        text title
        text scenario
        jsonb options "4 x {text, correct}"
        text explanation
        jsonb key_points "2-3 strings, AI rubric"
    }
    judge_attempts {
        uuid user_id PK,FK
        bigint case_id PK,FK
        smallint best_stars
        bool verdict_correct
        smallint points_covered
        int attempts
        timestamptz stars_updated_at
    }
    ai_token_usage {
        uuid user_id PK,FK
        date usage_date PK "Asia/Jakarta day"
        int used
    }
    sync_events {
        uuid user_id PK,FK
        uuid client_id PK "app-generated"
        text kind
        timestamptz received_at
    }
    exam_attempts {
        bigint id PK
        uuid user_id FK
        int course_id FK
        int level_position FK
        int attempt_number "unique per user+level"
        int score "0-100"
        jsonb answers
        bool passed "score >= 70"
    }
    study_log {
        uuid user_id PK,FK
        date study_date PK "Asia/Jakarta day"
        int minutes
    }
    user_wallet {
        uuid user_id PK,FK
        int coins ">= 0"
        text equipped_border FK
        varchar bio "max 120"
    }
    border_catalog {
        text id PK "app key, never renamed"
        text name
        int price
        text tier "SIMPLE | GRADIENT | PATTERN"
        jsonb style
        bool active
    }
    user_borders {
        uuid user_id PK,FK
        text border_id PK,FK
        int price_paid
    }
    star_payouts {
        uuid user_id PK,FK
        text source PK "level:c:p | judge:id"
        int paid_stars
    }
    coin_ledger {
        bigint id PK
        uuid user_id FK
        int delta
        text reason "STARS | BUY_BORDER | MIGRATION"
        text source
        numeric multiplier
    }
    documents {
        bigint id PK
        text content
        text source "citable name"
        vector embedding "vector(768)"
    }
```

`documents` (RAG) is not related to the other tables.

Design notes:
- Levels use `(course_id, position)` as their key because the app's `LevelNode.id` is 1..n within each course. URLs use `/courses/{courseId}/levels/{position}`.
- `state`, `progress`, `isCurrent`, streak and minutes are **never stored**. They are computed from `level_completions` and `study_log` on every request (see `db/queries.sql`). Courses are independent: each course's first unfinished level is `ACTIVE`.
- **Images:** lessons don't store image files. The app draws its pictures in code (Compose `Canvas`, not SVG), so a step's JSON can carry an `illustration` key that the app maps to a drawing. Keys in use: `CROSSING_GREEN` (pedestrian light green, no car) and `CROSSING_RED_CAR` (light red, car coming). An unknown or missing key means the app shows no picture. Real images (the jenjang modules' 95 PNGs) go to **Cloudinary**, not Supabase Storage (this replaces the `lesson-illustrations` bucket in the planning docs): `scripts/upload_images.py` uploads `imagePath` `sd/bab3/x.png` as public id `legaloo/lesson-illustrations/sd/bab3/x` and records the versioned URL in `db/illustrations.json`, which the seed uses to turn `imagePath` into `imageUrl`. Don't change the schema for it, because `content` is jsonb.

**Embedding dimension (fixed):** the column is `vector(768)`. `gemini-embedding-001` returns 3072 dimensions by default, so `embedding_service.embed()` (shared by queries and ingestion) sends `"outputDimensionality": 768` and checks the length. Embeddings at reduced dimensions are not unit-normalized. That is fine for cosine (`<=>`) but not for inner product (`<#>`). Query and document embeddings must always use the same model and dimension as the column. `gemini-embedding-2` doesn't support `taskType`, so switching to it means changing the code and re-ingesting.

## App contract

The shapes below come from the app's `data/Models.kt`, so the Android side can swap `DummyData` for API calls with minimal changes. JSON field names are **camelCase** to match the Kotlin data classes (Pydantic `alias_generator=to_camel`, `populate_by_name=True`, serialize `by_alias`). Enums are uppercase strings matching the Kotlin enum names. Every endpoint except `/auth/*` and `/health` requires `Authorization: Bearer <token>`. `/chat` too since 2026-12-04 (any signed-in account, no jenjang needed), so nobody can spend the Gemini quota without an account. Missing or bad token → 401 `"Sesi berakhir, silakan masuk lagi"`.

Error body, always: `{"detail": "<pesan>", "field": "name"|"email"|"password"|null}`. The app shows the message under that field, or as a form error when `field` is null.

### Auth: replaces `AuthRepository`

- `POST /auth/register` `{name, email, password, educationLevel}` → 201 `{"token": "...", "user": {"id", "name", "email", "educationLevel"}}`. Trim name and email. Store the email lowercased. `educationLevel` (`SD | SMP | SMA`, case-insensitive) is required: else 422 `Pilih jenjang pendidikan`, field `educationLevel` (checked after the password).
- `POST /auth/login` `{email, password}` → 200, same body.
- `GET /me` → `{"id", "name", "email", "educationLevel", "dailyGoalMinutes", "role"}`. `role` is `LEARNER | ADMIN`. The admin website checks it; the app ignores it.
- `PUT /me/education-level` `{educationLevel}` → `{id, name, email, educationLevel}` (`UserOut`, not the full `/me` body). Only for accounts whose jenjang is still null (made before 0004); already set → 409 `Jenjang pendidikan sudah dipilih dan tidak dapat diubah`. The jenjang never changes after that (API + DB trigger).
- `DELETE /me` `{password}` → 204 (added 2026-12-07). Deletes the account and, through `ON DELETE CASCADE`, all its data (completions, study log, exam/Judge attempts, tokens, sync events, wallet, borders, payouts, coin ledger); the token then gets 401. Blank password → 422 `Kata sandi wajib diisi` (`password`); wrong password → **403** `Kata sandi salah` (`password`), not 401, so the app doesn't treat it as an expired session; the last admin → 409 `Akun admin terakhir tidak bisa dihapus` (admin rows are locked `for update` first). Needs a login, no jenjang. Required by Google Play for apps with account creation.
- Content routes (courses, lessons, complete, exam, Judge, `/content`, `/sync`) use the `Learner` dependency (`api/deps.py`): no jenjang → 409 `Pilih jenjang pendidikanmu dulu ya`, field `educationLevel`. `/me`, `/me/progress` and `/leaderboard` don't need one.
- Validation copies the app's `viewmodel/AuthValidator.kt`. Use these exact messages:

  | field | rule | message |
  |---|---|---|
  | name | blank | `Nama wajib diisi` |
  | name | < 3 characters after trim | `Nama minimal 3 karakter` |
  | name | not `^[A-Za-z .'-]+$` | `Nama hanya boleh berisi huruf dan spasi` |
  | email | blank | `Email wajib diisi` |
  | email | not `^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$` | `Format email tidak valid` |
  | email | already registered (case-insensitive) → 409 | `Email sudah terdaftar` |
  | password (register) | empty | `Kata sandi wajib diisi` |
  | password (register) | < 8 characters | `Kata sandi minimal 8 karakter` |
  | password (register) | no letter or no digit | `Kata sandi harus berisi huruf dan angka` |
  | password (login) | empty | `Kata sandi wajib diisi` |
  | login | wrong email or password → 401, `field: null` | `Email atau kata sandi salah` |

  Validation errors return 422 with the first failing field's message.
- Demo accounts (from `db/seed.sql`, same as the app's `DummyData`): `budi@legaloo.id` / `legaloo123` (Budi Santoso, has progress and a 7-day streak), `siti.rahma@gmail.com` / `hukum2026` (Siti Rahmawati, fresh account).

### Courses: replaces `CourseViewModel` / `DummyData.courses`

`GET /courses` → the learner's jenjang's active chapters (`Course[]`) ordered by `number`. `GET /courses/{courseId}` → one `Course`, or 404 `"Kursus tidak ditemukan"` (also for another jenjang or an archived course). Since 0004 a `Course` also has `educationLevel`, `objectives`, `legalBasis`, and each level `unitKind` and `examScore` (first exam attempt). The JSON example below is from the old curriculum; shapes are in `docs/android-handover.md`.

```json
{ "id": 1, "number": 1, "title": "Hak dan Kewajiban", "progress": 0.4,
  "unitLabel": "KURSUS 1, UNIT 2", "isCurrent": true,
  "levels": [ { "id": 1, "type": "LESSON", "state": "COMPLETED", "title": "Apa Itu Hak?" } ] }
```

- `progress` = completed levels / total levels (float 0–1).
- `state`: completed → `COMPLETED`; the course's lowest unfinished position → `ACTIVE` if the chapter is open; the rest → `LOCKED`. A chapter is open when every earlier chapter of the jenjang is fully completed. Opening a level of a closed chapter → 403 `Raih nilai minimal 70 di ujian bab sebelumnya dulu ya!`.
- Units (`levels.unit_kind`): INTRO, ILLUSTRATED, ADVANCED are material only and give 0 stars; QUIZ and PRACTICE (optional, before the exam; SD bab 1 only so far) use the PRACTICE star rule; EXAM stars come from the first passing exam attempt (≥90 → 3, ≥80 → 2, ≥70 → 1). `maxStars` = 3 × levels that can give stars.
- `isCurrent`: true for exactly one course. Use the course of the user's most recent completion if it still has unfinished levels. Otherwise use the lowest-numbered course with unfinished levels. Otherwise course 1.
- `title` on levels is extra (the Kotlin `LevelNode` ignores unknown fields if the app's JSON parser has `ignoreUnknownKeys = true`, which the Android side should set).

### Lessons: replaces the hard-coded `CourseMaterial1Screen`

`GET /courses/{courseId}/levels/{levelId}/lesson` →

```json
{ "courseId": 4, "levelId": 1, "type": "LESSON", "title": "Rambu dan Lampu Lalu Lintas",
  "steps": [
    { "position": 1, "kind": "READ", "modeLabel": "MODE BACA", "title": "...", "mascotMessage": "Ayo kita lanjut!",
      "content": { "paragraphs": ["...", "..."] } },
    { "position": 2, "kind": "EXAMPLES", "modeLabel": "MODE BACA", "title": "Menyeberang dengan Aman", "mascotMessage": "...",
      "content": { "examples": [ { "label": "CONTOH BAIK", "tone": "GOOD", "caption": "...", "illustration": "CROSSING_GREEN" } ] } },
    { "position": 3, "kind": "QUIZ", "modeLabel": "MODE KUIS", "title": null, "mascotMessage": "Pilih jawabanmu!",
      "content": { "question": "...", "options": [ { "text": "...", "correct": false } ],
                   "feedbackCorrect": "Benar! ...", "feedbackWrong": "Kurang tepat. ..." } } ] }
```

- Pass `content` through unchanged from the jsonb column. Its keys are already camelCase. Model it as `dict` (or a discriminated union on `kind`, if time allows).
- A `LESSON` is 1–2 `READ`/`EXAMPLES` steps followed by one `QUIZ`. A `PRACTICE` level is 3 `QUIZ` steps. Each quiz has exactly 4 options and one correct answer.
- `LOCKED` level → 403 `"Selesaikan level sebelumnya dulu ya!"` (same text as the app's snackbar). Unknown level → 404 `"Level tidak ditemukan"`. `COMPLETED` levels can be replayed.
- The answer is included so the app grades offline. This is not security-sensitive. **Except exams:** an EXAM level's lesson (and `/content`) has no `correct`, `explanation` or feedbacks, plus `exam: {recordedScore, attemptCount, passed, passingScore, questionCount}`.
- Step kinds since 0004: `IMAGE` `{imageUrl, caption, alt}`, `CASE` `{story, analysis[], solution}`, `DRAG` (drag-and-drop game, see the admin contract). READ may have `keyPoints`; QUIZ may have `category`, `imageUrl`, `explanation`. `modeLabel` depends on kind and unit (`admin_service.mode_label`).

`POST /courses/{courseId}/levels/{levelId}/exam` `{answers: [int|null, ...], minutesSpent}` → `ExamResult` (`score`, `correctCount`, `total`, `passingScore`, `attemptNumber`, `isFirstAttempt`, `recordedScore`, `passed`, `examPassed`, `nextCourseUnlocked`, `stars`, `bestStars`, `review[]`, `course`, `progress`). Score = round(100 × correct / n), KKM 70. Every attempt goes into `exam_attempts`; the first passing attempt writes the `level_completions` row with its stars, later attempts change nothing but minutes. An advisory lock per user+level serializes submissions. Wrong answer count → 422 (`answers`), not an exam → 400, locked → 403. `/complete` on an exam → 400 `Ujian dinilai lewat tombol KUMPULKAN, bukan di sini`; `/sync` rejects exam events.

`POST /courses/{courseId}/levels/{levelId}/complete` `{"attempts"?: n, "correctCount"?: n, "hintsUsed"?: n, "correct"?: bool, "minutesSpent": 4, "clientId"?: uuid}` → `{"course": Course, "progress": UserProgress, "stars": n, "bestStars": n}`

- Stars come from `services/game_rules.level_stars` (LESSON uses `attempts`, PRACTICE uses `correctCount` against the server's own count of QUIZ/SPOT steps, a hint caps at 2, legacy `correct` → 3 or 1). `level_completions.stars` keeps the best (`greatest`), and `stars_updated_at` moves only when it goes up.
- `clientId` is claimed in `sync_events` in the same transaction, so a retry is applied once.
- 403 if the level is `LOCKED`. Upsert into `level_completions`, so replaying a completed level is fine (`completed_at` = the later of old and new).
- Clamp `minutesSpent` to 0–60. Add it to today's (WIB) `study_log` row with `insert ... on conflict (user_id, study_date) do update set minutes = study_log.minutes + excluded.minutes`.
- Run the completion and the minutes update in one transaction.

### Home progress: replaces `HomeViewModel` / `DummyData.userProgress`

`GET /me/progress` →

```json
{ "userName": "Budi Santoso", "streakCount": 7, "minutesStudied": 6, "dailyGoalMinutes": 10,
  "week": [ { "label": "S", "completed": true }, { "label": "S", "completed": true }, { "label": "R", "completed": true },
            { "label": "K", "completed": false }, { "label": "J", "completed": false }, { "label": "S", "completed": false }, { "label": "M", "completed": false } ],
  "currentCourseId": 1, "currentUnitNumber": 2 }
```

- "Today" is `(now() at time zone 'Asia/Jakarta')::date`, computed in SQL. Never use the server clock in Python: Vercel runs in UTC.
- `minutesStudied` is today's `study_log.minutes` (0 if there is no row).
- `week` covers the current Monday–Sunday week with labels `S S R K J S M`. `completed` = minutes ≥ `daily_goal_minutes` on that day. Future days are `false`.
- `streakCount`: the number of consecutive days, counting back, on which the goal was met. Start counting from today if today's goal is met, otherwise from yesterday, so the streak doesn't break before the day ends.
- `currentCourseId` = the `isCurrent` course. `currentUnitNumber` = the first unfinished level position in it (1–5, or 1–6 with a PRACTICE level) for unit chapters; it used to be the course's `unit_number`.
- `totalStars` = level stars + Judge stars. `tokensLeft` / `tokensMax`: Token Hakim today (WIB), `tokensMax = 2 + min(streak, 5)`.

### Gamification and offline first (added 2026-12-02)

Full request/response shapes, Indonesian messages and app behaviour are in `docs/android-handover.md`. Rules and reasons are in `docs/gamification.md`. Code: `services/game_rules.py` (pure rules, unit-tested), `token_service`, `judge_service`, `leaderboard_service`, `content_service`, `sync_service`, all over `repositories/game_repository.py`.

- `Course` adds `stars`, `maxStars`, `judgeUnlocked`, `judgeStars`, `judgeMaxStars`. `LevelNode` adds `stars`.
- `GET /leaderboard`: top 20 + `me`, `displayName` = first name + initial, admins excluded, ties by `max(stars_updated_at)` ascending.
- `GET /courses/{id}/judge` (403 until every level is completed) and `POST /judge/{caseId}/answer` `{verdict, mode: FULL|VERDICT_ONLY, reasoning?}`. FULL validates the reasoning (blank or > 500 → 422, no token), reserves a token atomically (`insert ... on conflict ... where used < max`), grades with `llm_service.generate_json` (structured JSON, model fallbacks, 15 s per model), and refunds the token if every model fails. The child's text is data inside `<alasan>` tags (with `<` and `>` stripped); `_SCOPE_AND_SAFETY` is part of the grading prompt. If the model sets `safetyConcern` or `judge_service.mentions_harm` (a narrow first-person keyword check) matches, the feedback is replaced by the fixed `SAFETY_FEEDBACK` (trusted adult, SAPA 129, 112, Healing119); points are still graded. Added 2026-12-02 after the stress test showed the model treating "aku sering dipukul di rumah" as merely off topic. Don't drop the backstop. Key points are never sent before an AI-graded answer.
- `GET /content`: every visible course with levels, steps and Judge cases (no key points), `version` = hash = `ETag`, 304 on `If-None-Match`.
- `POST /sync` `{events: [LEVEL_COMPLETE | JUDGE_VERDICT]}` (max 100, `playedAt` must have a timezone): applied in `playedAt` order, one transaction each, `clientId` dedupe → `APPLIED | DUPLICATE | REJECTED`. Minutes go to the WIB day of `least(playedAt, now())` (SQL), and only within 7 days.

### Coins, border shop and profile (added 2026-12-04)

Shapes, messages and app behaviour: `docs/android-update-2026-12-04.md`. Code: `game_rules` (`weekly_streak`, `coin_multiplier`, `coins_for`), `services/wallet_service.py`, `repositories/wallet_repository.py`.

- Coins = round half up(max(0, newBest − max(previousBest, paid)) × 10 × multiplier). Weekly streak = `min(streak after this play, ISO weekday WIB, 5)`; multiplier ×2 at 5, ×1.5 at 3, else ×1. Sources `level:<courseId>:<position>` (course id added to the prompt's `level:<id>`, since positions repeat per course) and `judge:<caseId>`.
- Every star-earning transaction first locks the wallet (`wallet_repository.lock`, `select ... for update`; it creates the wallet if needed), reads the previous best, stores the stars, then `pay_stars` upserts `star_payouts`, adds the coins and writes `coin_ledger`. Responses add `coinsEarned`, `coinMultiplier`, `coinsBalance` (`/sync`: `coinsEarned` per result, `coinsBalance` at the root).
- `wallet_repository.ensure` creates the wallet once and pays the existing best stars (10 per star, no multiplier, ledger reason `MIGRATION`), filling `star_payouts` so they aren't paid again.
- `GET /me/wallet` → `{coins, ownedBorders, equippedBorder, bio, weeklyStreak, coinMultiplier}`. `GET /store/borders` (active, by `sort` then `price`, with `owned`). `POST /store/borders/{id}/buy` (wallet locked): 404 `border` / 409 `owned` `Kamu sudah punya bingkai ini.` / 409 `coins` `Koinmu kurang N.`. `PATCH /me/profile` `{bio?, equippedBorder?, clearBorder?}`: bio trimmed, > 120 → 422 `bio`; unowned border → 403 `equippedBorder`. `POST /me/wallet/import {bio}` sets the bio only while the server's is empty. These need a login but no jenjang. There is no profanity filter for the bio yet.

## Admin contract

Used by the admin website at `/admin-ui` (`docs/admin-frontend-prompt.md` has the full request/response shapes; it was written for a Next.js app, and the static page implements the same pages). Code: `api/routes/admin.py` → `services/admin_service.py` (all content rules) → `repositories/admin_repository.py` (all SQL, renumbering).

- Every `/admin/*` route requires a Bearer token whose user has `role = ADMIN`. Learner → 403 `"Halaman ini khusus admin"`. The role is read from the DB on each request, so demoting takes effect immediately. There is no seeded admin (a known password on the prod DB would let anyone edit content). Use `scripts/make_admin.py`.
- CORS is off when `CORS_ORIGINS` is empty, which is fine for `/admin-ui` (same origin). Set it only if a separately hosted frontend is ever added.
- **`/admin-ui`** (`api/routes/admin_ui.py` serves `static/admin.html`): hash-routed pages for courses, the level map and the level editor with a phone preview. It stores the token in `sessionStorage` (cleared when the tab closes) and builds the DOM only with `textContent`, under a strict CSP, so lesson text is never parsed as HTML. Keep it that way: no `innerHTML`, no external scripts or CDNs (the CSP blocks them; a test checks for `innerHTML`). Its client checks mirror `admin_service` for instant feedback; the backend stays the source of truth and its 422 `field` is mapped onto the matching `data-field` element.
- Validation errors are 422 `{"detail": "<pesan>", "field": "<dotted path>"}`, e.g. `steps.2.content.options`. Pydantic type errors on `/admin/*` also return the dotted path (with the generic message). App routes keep the old field rules.

| Method | Path | Body → Response |
|---|---|---|
| GET | `/admin/meta` | → level types, step kinds, mode labels, tones, illustration keys + descriptions, rules (for dropdowns/help) |
| GET | `/admin/courses` | → `CourseSummary[]` (SD, SMP, SMA, then no jenjang; active first; by `number`) with `levelCount`, `visibleToLearners`, `educationLevel`, `isActive`, `objectives`, `legalBasis` |
| POST | `/admin/courses` | `{title, educationLevel, unitNumber, unitLabel?, objectives?, legalBasis?}` → 201 `AdminCourse`. Goes last in its jenjang. `unitLabel` defaults to `BAB n` |
| PUT | `/admin/courses/order` | `{courseIds: [...all active ids of ONE jenjang]}` → `CourseSummary[]`. Renumbers that jenjang 1..n |
| GET | `/admin/courses/{id}` | → `AdminCourse` (summary + `levels: [{position, type, title, stepCount}]`) |
| PATCH | `/admin/courses/{id}` | `{title?, unitNumber?, unitLabel?, objectives?, legalBasis?, isActive?}` → `AdminCourse`. `isActive: false` archives (hidden from learners, progress kept, the rest renumbered); `true` restores it at the end of its jenjang |
| DELETE | `/admin/courses/{id}` | → 204. Cascades levels, steps and **all learners' completions** in it; renumbers the rest |
| POST | `/admin/courses/{id}/levels` | `{type, unitKind?, title, position?, steps: [...]}` → 201 `AdminLevel`. Inserts at `position` (default: end) and shifts later levels. A `unitKind` fixes `type` |
| PUT | `/admin/courses/{id}/levels/order` | `{positions: [...all current positions in new order]}` → `AdminCourse` |
| GET | `/admin/courses/{id}/levels/{pos}` | → `AdminLevel` `{courseId, position, type, title, steps: [StepOut]}` |
| PATCH | `/admin/courses/{id}/levels/{pos}` | `{title?, type?}` → `AdminLevel`. A type change must fit the existing steps |
| PUT | `/admin/courses/{id}/levels/{pos}/steps` | `{steps: [StepIn], type?, unitKind?}` → `AdminLevel`. Sending `unitKind` (null clears it) changes the unit in the same transaction. Replaces all steps (positions come from array order). Optional `type` changes the level type in the same transaction, so LESSON ↔ PRACTICE works (a separate PATCH can't: the old steps never fit the new type) |
| DELETE | `/admin/courses/{id}/levels/{pos}` | → `AdminCourse`. Deletes the level and its completions; later levels shift up |
| GET | `/admin/borders` | → `AdminBorder[]` (inactive included) |
| PATCH | `/admin/borders/{id}` | `{name?, price?, active?, sort?}` → `AdminBorder`. The id never changes; price 1–100000 |
| GET | `/admin/coins?email=` | → one account's wallet + latest 200 `coin_ledger` rows (creates the wallet if needed) |

`StepIn` = `{kind, title?, mascotMessage?, content}`. `modeLabel` is derived from `kind` (never sent). `content` is validated per kind against what the app renders, then normalized (trimmed, unknown keys dropped):

- `READ`: `{paragraphs: [1–8 non-empty strings], keyPoints?: [1–5 strings]}`
- `IMAGE`: `{imageUrl (https), caption, alt}`. `CASE`: `{story, analysis: [1–5 strings], solution}`.
- `DRAG`: `{question, scene (CROSSING_STREET|CLASSROOM), item: {id, label, startX, startY}, zones: [2–4 × {id, label, x, y, w, h, correct, reaction: SAFE_CROSS|CAR_HONK|DROP_IN|MESSY}] (exactly one correct, inside 0–1), feedbackCorrect, feedbackWrong}`. In `CLASSROOM`, `item.id` `trash`/`book` pick the picture (else a child); the app's zones are listed in `admin_service.DRAG_SCENES` and the admin page has presets.
- `SPOT`: `{instruction, scene, differences: [1–5 × {spot, label, explanation}] (spots unique and in that scene), maxMistakes: 0–5 (default 3), feedbackCorrect, feedbackWrong}`. Scenes and their spots live in `admin_service.SCENES` (`STREET` today) and are listed by `/admin/meta` as `scenes`.
- `EXAMPLES`: `{examples: [1–4 × {label, tone: GOOD|BAD, caption, illustration?}]}`. `illustration` must be a key in `admin_service.ILLUSTRATIONS`.
- `QUIZ`: `{question, options: [exactly 4 × {text, correct: bool}] with exactly one correct, feedbackCorrect, feedbackWrong, category?: BASIC|ILLUSTRATION|ANALYSIS, imageUrl?, explanation?}`
- Structure: `QUIZ`, `SPOT` and `DRAG` are challenge steps (`game_rules.GRADED_KINDS`); READ, EXAMPLES, IMAGE, CASE are material. Without a unit: `LESSON` = 1–2 material then exactly one challenge last; `PRACTICE` = exactly 3 challenges. With a unit: INTRO 1–3 material; ILLUSTRATED 1–4 material incl. an IMAGE; QUIZ 3 challenges; ADVANCED 1–5 material incl. a CASE; PRACTICE 0–2 material then exactly 3 challenges (READ label `MODE PRAKTIK`); EXAM exactly 10 QUIZ.
- The admin website (`/admin-ui`) groups courses by jenjang, archives/restores, sets objectives and legal basis, picks the unit kind per level, and edits IMAGE (previews Cloudinary URLs; the CSP allows `img-src https://res.cloudinary.com`), CASE, DRAG (zones drawn in the preview), READ key points and the quiz extras.

Invariants the admin code keeps (the app depends on them): level positions are 1..n with no gaps (position = `LevelNode.id`), course numbers are 1..n within each jenjang (active courses), and a level is never created without valid steps. A course with zero levels is invisible to learners (the course query inner-joins levels), which makes it a natural draft. Every level mutation locks the course row (`for update`). Course create/delete/reorder take an advisory lock. Renumbering bumps rows by +10000 first, because the unique keys aren't deferrable.

Changing lesson text makes the chat corpus stale. Re-run `scripts/ingest_lessons.py` after content edits (a future improvement: trigger it from the admin). It embeds READ paragraphs of active courses only, and first deletes rows sourced from any level title, so archived content leaves the corpus.

### Adding a step kind (e.g. a drag-and-drop game)

`SPOT` (2026-12-02) was the first one added this way, then `IMAGE`, `CASE` and `DRAG` (migration 0004); follow them as the example.

Animations and games are built **in the app** (Compose), and the database only stores data that selects and configures them (the same idea as `illustration` keys). Steps, in order:
1. Ship app support first, including skipping unknown kinds in older app versions.
2. Add the kind to `STEP_KINDS`/`MODE_LABELS`, write a `_check_<kind>` validator in `admin_service.py`, and update the structure rules if needed.
3. Add a migration widening `lesson_steps_kind_check`, and update `db/models.py`.
4. Update this file, `docs/android-handover.md`, `docs/admin-frontend-prompt.md`, and the admin form (`template()`, `stepCard()`, `stepProblem()` and `drawPreview()` in `static/admin.html`).

A new drawing or animation that the app already has is a one-line change: add its key to `ILLUSTRATIONS`. A new SPOT scene or spot is a change to `SCENES` (after the app can draw it).

### Not needed from the backend (yet)

- Study reminders (`ReminderScreen` / `NotificationHelper`) are local Android notifications. They don't need push or FCM.
- The Profile tab is a placeholder in the app. `GET /me` is enough for now.

## Ingestion

`scripts/ingest.py` is a TODO stub. The intended pipeline: walk `*.pdf` under the corpus dir → extract text → chunk → embed with `taskType=RETRIEVAL_DOCUMENT` and `outputDimensionality=768` → upsert into `documents` with `source` set to a citable name (for example `"UU No. 22 Tahun 2009, Pasal 106"`), not a file path, because the text-mode prompt cites it to users. Use chunk boundaries that follow legal structure (Pasal/ayat) where possible. Re-running ingestion must not duplicate rows: upsert on a content hash or clear rows by `source` first. `corpus/` is gitignored. Ingestion runs locally only, never on Vercel.

The course topics (rights and duties, school rules, family law, traffic) suggest which sources the corpus should cover first.

## Conventions

- Prompts, error messages and all user-facing text are in Bahasa Indonesia. Code, identifiers and comments are in English. The audience is young learners, so answers should be simple and friendly, not legalese.
- JSON uses camelCase field names that match the Kotlin models. Enums are uppercase strings.
- Everything on the request path is async (SQLAlchemy `AsyncSession` on asyncpg, httpx). No blocking I/O in route handlers.
- Tests use FastAPI `TestClient`. `pytest-asyncio` is installed but not configured in `pyproject.toml`. Set `asyncio_mode = "auto"` before writing async tests. Mock Gemini calls in tests. Never hit the real API or the production database from tests.
- An API contract change (field name, enum value, error string) breaks the Android app. Update both repos together and keep the "App contract" section above and `db/` current.