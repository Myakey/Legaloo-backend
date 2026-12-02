# Legaloo — backend

FastAPI server for the Legaloo Android app (learning basic Indonesian law) and its
admin website. Three jobs:

1. **App API**: accounts, courses/levels, lessons, progress and streaks.
2. **"Tanya Legaloo" chat**: RAG over the lesson texts. Retrieval runs here; embeddings
   and generation are remote calls to the Gemini API (free tier, no credit card).
3. **Admin API** (`/admin/*`) and admin website (`/admin-ui`): create, edit, reorder and delete
   courses, levels and lesson steps.

Production: https://legaloo-backend.vercel.app (docs at `/docs`).

## Run locally

    uv sync
    cp .env.example .env     # fill in DATABASE_URL, GEMINI_API_KEY, JWT_SECRET
    uv run alembic upgrade head
    uv run uvicorn legaloo.main:app --reload --host 0.0.0.0 --port 8000

Then run `db/seed.sql` in the Supabase SQL editor for the curriculum and demo accounts.

## Test

    uv run pytest                                          # unit tests, no DB or Gemini needed
    uv run python scripts/smoke_test.py [base-url]         # end-to-end, changes Budi's progress
    uv run python scripts/smoke_admin.py <email> <pw> [base-url]   # admin end-to-end, cleans up

Both smoke scripts default to `http://localhost:8000`. Re-run `db/seed.sql` (Part 2 is
enough) after `smoke_test.py` to reset the demo account.

## Admins

There is no seeded admin. Register an account normally, then:

    uv run python scripts/make_admin.py someone@example.com

Then open `/admin-ui` (e.g. http://localhost:8000/admin-ui or
https://legaloo-backend.vercel.app/admin-ui) and log in with that account. It is one static
page (`src/legaloo/static/admin.html`, plain HTML + JS) served by the backend itself, so
it deploys with the API and needs no CORS.

## Chat corpus

**Safety stress test.** Legaloo's users are children, so the chatbot is tested against
hostile and upsetting input: prompt injection, requests for help breaking the law,
grooming, abuse and self-harm disclosures, hate, personal-data bait, malformed input and
parallel load. Each answer is checked automatically and printed for a human to read:

    uv run python scripts/stress_chat.py http://localhost:8000      # or the Vercel URL


    uv run --group ingest python scripts/ingest_lessons.py   # embeds every READ paragraph

Re-run it after admins change lesson text. It replaces old rows, so it never duplicates.

## Deploy

    vercel --prod

Set these env vars in the Vercel dashboard: `DATABASE_URL`, `GEMINI_API_KEY`, `JWT_SECRET`,
and optionally `CORS_ORIGINS` (only for a separately hosted frontend; `/admin-ui` doesn't
need it). Run migrations from your machine
(`uv run alembic upgrade head`), never on Vercel.

## Layout

    api/index.py                    Vercel shim
    src/legaloo/
      main.py                       FastAPI app; registers routers, CORS
      api/routes/                   auth, courses, lessons, chat, admin, health
      api/deps.py                   get_current_user, get_admin_user
      core/                         settings, errors, security (bcrypt/JWT), HTTP client
      db/models.py                  ORM models (Alembic source of truth)
      schemas/                      Pydantic request/response models (camelCase)
      repositories/                 all SQL
      services/                     business logic (courses, lessons, admin rules, chat)
    alembic/versions/               migrations
    db/seed.sql, db/queries.sql     curriculum + demo accounts; tested state/streak SQL
    scripts/                        ingestion, smoke tests, make_admin (local only)
    docs/                           Android handover, admin frontend brief
