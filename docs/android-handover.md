# Legaloo backend: handover for the Android app

Status 2026-12-01: auth, courses, progress, lessons, level completion **and the chat** are implemented. All of it passes the end-to-end smoke test (`scripts/smoke_test.py`) against a real Postgres. The lesson content is now edited through an admin website (`/admin-ui`), so courses, levels and steps can change without an app update. The app must therefore always load them from the API, never from `DummyData`.

**Update 2026-12-02 (production database migrated and seeded; live on Vercel once the backend is deployed):** stars, Token Hakim, the leaderboard, Judge Mode, the `SPOT` (spot the difference) game step, and offline-first support (`GET /content` and `POST /sync`). See "Offline first", "Stars", "Spot the difference", "Judge Mode" and "Leaderboard" below. `/complete`, `/courses` and `/me/progress` gained fields. Old fields still work, so the current app keeps running.

## Base URL

**Use this in the app:**

```
https://legaloo-backend.vercel.app
```

Interactive docs: https://legaloo-backend.vercel.app/docs

Local dev only (backend running in WSL): emulator `http://10.0.2.2:8000`, USB phone with `adb reverse tcp:8000 tcp:8000` → `http://localhost:8000`.

App setup needed:
- `<uses-permission android:name="android.permission.INTERNET" />` in the manifest.
- The production URL is HTTPS, so no cleartext config is needed. Only the local `http://` dev URLs need a **debug-only** `networkSecurityConfig` that allows cleartext.
- JSON parser: `Json { ignoreUnknownKeys = true }` (the API sends a few extra fields, such as level `title`).

## Conventions

- JSON field names are **camelCase**, matching `data/Models.kt`. Enums are uppercase strings matching the Kotlin enum names.
- Every endpoint except `/auth/*`, `/health` and `/chat` needs the header `Authorization: Bearer <token>`.
- Tokens last 30 days. There is no refresh endpoint. On any **401**, clear the stored token and go to the login screen.
- **Every error** has the same body:

  ```json
  { "detail": "Pesan untuk pengguna", "field": "name" | "email" | "password" | null }
  ```

  Show `detail` under the matching form field, or as a form/snackbar error when `field` is `null`. Messages are already in Indonesian and ready to display.

## Endpoints

| Method | Path | Auth | Replaces in the app |
|---|---|---|---|
| POST | `/auth/register` | – | `AuthRepository.register` |
| POST | `/auth/login` | – | `AuthRepository.login` |
| GET | `/me` | Bearer | current user (profile) |
| GET | `/me/progress` | Bearer | `HomeViewModel` / `DummyData.userProgress` |
| GET | `/courses` | Bearer | `CourseViewModel` / `DummyData.courses` |
| GET | `/courses/{courseId}` | Bearer | one course |
| GET | `/courses/{courseId}/levels/{levelId}/lesson` | Bearer | hard-coded `CourseMaterial1Screen` |
| POST | `/courses/{courseId}/levels/{levelId}/complete` | Bearer | finishing a level |
| GET | `/content` | Bearer | the offline content bundle (all lessons and Judge cases) |
| POST | `/sync` | Bearer | results played offline |
| GET | `/leaderboard` | Bearer | the star leaderboard |
| GET | `/courses/{courseId}/judge` | Bearer | Judge Mode cases for a finished course |
| POST | `/judge/{caseId}/answer` | Bearer | a Judge verdict (+ reasoning) |
| POST | `/chat` | – | "Tanya Legaloo" |
| GET | `/health` | – | server check |

`levelId` is the level's position within its course (1..n), the same as `LevelNode.id`.

### POST /auth/register

```json
{ "name": "Andi Wijaya", "email": "andi@example.com", "password": "rahasia123" }
```

**201**:

```json
{ "token": "eyJ...", "user": { "id": "uuid", "name": "Andi Wijaya", "email": "andi@example.com" } }
```

The name and email are trimmed, and the email is stored lowercase. Validation matches `AuthValidator.kt`. The first failing field is returned with **422**:

| field | message |
|---|---|
| name | `Nama wajib diisi` / `Nama minimal 3 karakter` / `Nama hanya boleh berisi huruf dan spasi` |
| email | `Email wajib diisi` / `Format email tidak valid` |
| password | `Kata sandi wajib diisi` / `Kata sandi minimal 8 karakter` / `Kata sandi harus berisi huruf dan angka` |

Email already registered (case-insensitive) → **409** `Email sudah terdaftar`, `field: "email"`.

### POST /auth/login

```json
{ "email": "budi@legaloo.id", "password": "legaloo123" }
```

**200**: same body as register. Wrong email or password → **401** `Email atau kata sandi salah`, `field: null`. Empty fields or a bad email format → 422, as for register.

### GET /me

```json
{ "id": "uuid", "name": "Budi Santoso", "email": "budi@legaloo.id", "dailyGoalMinutes": 10, "role": "LEARNER" }
```

### GET /me/progress

```json
{ "userName": "Budi Santoso", "streakCount": 7, "minutesStudied": 6, "dailyGoalMinutes": 10,
  "week": [ { "label": "S", "completed": true }, { "label": "S", "completed": false },
            { "label": "R", "completed": false }, { "label": "K", "completed": false },
            { "label": "J", "completed": false }, { "label": "S", "completed": false },
            { "label": "M", "completed": false } ],
  "currentCourseId": 1, "currentUnitNumber": 2,
  "totalStars": 18, "tokensLeft": 7, "tokensMax": 7 }
```

- `totalStars`: level stars plus Judge stars (the leaderboard number).
- `tokensLeft` / `tokensMax`: Token Hakim for today (WIB). `tokensMax = 2 + min(streakCount, 5)`. They reset at midnight WIB.
- `week` is always 7 items, Monday to Sunday. `completed` means the daily goal was met that day. Future days are `false`.
- `minutesStudied` counts today only (WIB). The streak doesn't break until the day is over.

### GET /courses and GET /courses/{courseId}

`/courses` returns a list ordered by `number`. `/courses/{id}` returns one course, or **404** `Kursus tidak ditemukan`.

```json
{ "id": 1, "number": 1, "title": "Hak dan Kewajiban", "progress": 0.4,
  "unitLabel": "KURSUS 1, UNIT 2", "isCurrent": true,
  "levels": [ { "id": 1, "type": "LESSON",   "state": "COMPLETED", "title": "Apa Itu Hak?", "stars": 3 },
              { "id": 3, "type": "LESSON",   "state": "ACTIVE",    "title": "...", "stars": 0 },
              { "id": 5, "type": "PRACTICE", "state": "LOCKED",    "title": "...", "stars": 0 } ],
  "stars": 5, "maxStars": 15, "judgeUnlocked": false, "judgeStars": 0, "judgeMaxStars": 9 }
```

- `stars` on a level is the best result (1–3 once completed, 0 before). On the course, `stars` is the sum and `maxStars` is 3 × levels.
- `judgeUnlocked` is true when every level is completed and the course has Judge cases. `judgeStars` / `judgeMaxStars` are the Judge totals for the course card.

- `type`: `LESSON` | `PRACTICE`. `state`: `COMPLETED` | `ACTIVE` | `LOCKED`.
- `progress` is a float from 0 to 1. Exactly one course has `isCurrent: true`.
- Each course is independent: the first unfinished level in each course is `ACTIVE`.
- State is computed by the server. Don't cache it; re-fetch after completing a level (or use the `complete` response).

### GET /courses/{courseId}/levels/{levelId}/lesson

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

- Parse `content` according to `kind`:
  - `READ` has `paragraphs`.
  - `EXAMPLES` has `examples[]` with `label`, `tone` (`GOOD`/`BAD`), `caption` and an optional `illustration`.
  - `QUIZ` has `question`, `options` (always 4, one with `correct: true`), `feedbackCorrect` and `feedbackWrong`.
  - `SPOT` (`modeLabel` `MODE MAIN`) is the spot-the-difference game. See "Spot the difference" below.
- QUIZ and SPOT are the **challenge** steps. A `LESSON` is 1–2 READ/EXAMPLES steps, then one challenge. A `PRACTICE` level is 3 challenges.
- `illustration` keys: `CROSSING_GREEN`, `CROSSING_RED_CAR`. Draw these in Compose. For an unknown or missing key, show no picture.
- The answers are included, so grade the quiz in the app.
- Locked level → **403** `Selesaikan level sebelumnya dulu ya!` (same text as the snackbar). Unknown level → **404** `Level tidak ditemukan`. Completed levels can be replayed.

### POST /courses/{courseId}/levels/{levelId}/complete

Call this when the user finishes the level. Send the raw results; the server computes the stars.

```json
{ "attempts": 1, "minutesSpent": 4, "clientId": "5f0c...-uuid" }          // LESSON
{ "correctCount": 2, "hintsUsed": 0, "minutesSpent": 4, "clientId": "..." } // PRACTICE
```

- `attempts` (LESSON): how many tries the challenge took until it was right, 1 or more.
- `correctCount` (PRACTICE): how many of the 3 challenges were right on the first try.
- `hintsUsed`: hints used in the level (for later; send 0 today).
- `clientId` (optional, recommended): a UUID you make up for this play. If the request times out and you send it again, or it also ends up in `/sync`, it is applied once.
- Older app versions can keep sending `{ "correct": true, "minutesSpent": 4 }` (true counts as 3 stars, false as 1).

**200**:

```json
{ "course": { ...same shape as GET /courses/{id}, with the new states and stars... },
  "progress": { ...same shape as GET /me/progress... },
  "stars": 2, "bestStars": 3 }
```

- `stars` is this play's result, so show it on the result screen. `bestStars` is the kept best, shown on the level map. Stars never go down.
- `minutesSpent` is added to today's study minutes (clamped to 0–60).
- Use the response to update the course map and the home screen without extra requests.
- Locked level → **403**. Calling it again on a completed level is fine.

## Stars

Mirror this in the app so the result screen works offline. The server recomputes the stars when it receives the result, and the server's number is the one stored.

| Level | 3 stars | 2 stars | 1 star |
|---|---|---|---|
| LESSON | right on the 1st try | right on the 2nd try | more tries |
| PRACTICE (3 challenges) | 3/3 | 2/3 | 0–1 |
| Judge case, AI-graded | right verdict + every key point | right verdict + some key points | wrong verdict, or no key points |
| Judge case, verdict only (offline or no tokens) | – | – | right verdict (a wrong verdict gets 0) |

- Using any hint caps a level at 2 stars.
- Finishing a level always completes it, even with wrong answers. Only the stars change.

## Spot the difference (`SPOT` step)

The app draws the game in Compose `Canvas`; the backend only says which scene and which spots differ (the same idea as `illustration` keys).

```json
{ "position": 2, "kind": "SPOT", "modeLabel": "MODE MAIN", "title": "Temukan Pelanggarannya",
  "mascotMessage": "Ketuk yang melanggar!",
  "content": {
    "instruction": "Temukan 4 pelanggaran di gambar kanan!",
    "scene": "STREET",
    "differences": [
      { "spot": "RIDER_HELMET", "label": "Pengendara motor tanpa helm",
        "explanation": "Pengemudi sepeda motor wajib memakai helm SNI (UU No. 22 Tahun 2009)." } ],
    "maxMistakes": 3,
    "feedbackCorrect": "Hebat, detektif! ...", "feedbackWrong": "Belum semua ketemu. ..." } }
```

How to build it:
- Draw `scene` twice, side by side or stacked. The **left** picture follows the rules everywhere. The **right** picture draws every listed `spot` in its rule-breaking version. Spots that aren't listed look the same in both pictures.
- The app owns each spot's drawing and its tap area. A tap inside an unfound spot's area marks it found and shows its `label` and `explanation`. A tap anywhere else is a mistake.
- The challenge is **right** when every difference is found with at most `maxMistakes` wrong taps. Otherwise show `feedbackWrong` and let the child retry; each retry counts as one more `attempts` for stars.
- Scene `STREET` and its spots (the app must be able to draw all of them):

  | spot | rule-breaking version (right picture) |
  |---|---|
  | `PEDESTRIAN_LIGHT` | a child crossing while the pedestrian light is red |
  | `ZEBRA_CROSS` | someone crossing away from the zebra crossing |
  | `RIDER_HELMET` | a motorbike rider without a helmet |
  | `PASSENGER_HELMET` | a motorbike passenger without a helmet |
  | `UNDERAGE_RIDER` | a child in an SMP uniform riding a motorbike |
  | `PHONE_CROSSING` | someone crossing while looking at a phone |

- The seed has one SPOT level: course 4, level 4 "Detektif Jalan Raya" (the old practice level moved to position 5). `GET /admin/meta` lists the scenes and spots. New scenes are added to the backend only after the app can draw them.
- An app version that doesn't know `SPOT` skips the step, as it does for any unknown kind.

## Offline first

The app should work without a connection and sync when it's back online.

1. **Content:** `GET /content` returns every course, level, step and Judge case in one response, plus a `version`. Store it, for example in Room. Next time, send `If-None-Match: "<version>"` (the `ETag` header). An unchanged bundle returns **304** with no body. Refresh it on app start and after login.

   ```json
   { "version": "3f2a9c...", "courses": [ { "id": 1, "number": 1, "title": "...", "unitNumber": 2, "unitLabel": "...",
       "levels": [ { "id": 1, "type": "LESSON", "title": "...", "steps": [ ...same as the lesson endpoint... ] } ],
       "judgeCases": [ { "id": 1, "position": 1, "title": "...", "scenario": "...",
                         "options": [ { "text": "...", "correct": false } ], "explanation": "...", "keyPointCount": 3 } ] } ] }
   ```

   The bundle holds no progress. Lock states come from the cached `GET /courses` plus what was played offline: a level unlocks when the one before it is completed.
   Pictures are drawn in Compose, so nothing else needs downloading. If an `imageUrl` field is added one day, prefetch it with the bundle.
2. **Playing offline:** grade quizzes, SPOT games and Judge verdicts in the app, show the stars from the table above, and put the result in a local queue with a fresh `clientId` and `playedAt` (the time it was played, **with a timezone offset**, e.g. `2026-12-02T09:15:00+07:00`).
3. **Syncing:** when online, send the queue (at most 100 events per call):

   ```json
   POST /sync
   { "events": [
       { "type": "LEVEL_COMPLETE", "clientId": "uuid", "playedAt": "2026-12-02T09:15:00+07:00",
         "courseId": 1, "levelId": 3, "attempts": 1, "minutesSpent": 4 },
       { "type": "JUDGE_VERDICT", "clientId": "uuid", "playedAt": "2026-12-02T09:20:00+07:00",
         "caseId": 4, "verdict": 1 } ] }
   ```

   **200**:

   ```json
   { "results": [ { "clientId": "uuid", "status": "APPLIED", "stars": 3, "detail": null },
                  { "clientId": "uuid", "status": "REJECTED", "stars": null, "detail": "Selesaikan level sebelumnya dulu ya!" } ],
     "courses": [ ...same as GET /courses... ], "progress": { ...same as GET /me/progress... } }
   ```

   - Results come back in the order you sent the events. The server applies them in `playedAt` order, so completing level 3 and then level 4 offline works in one batch.
   - Remove `APPLIED` and `DUPLICATE` events from the queue (`DUPLICATE` means it was already applied, for example by an earlier sync that timed out). Remove `REJECTED` events too: they will never apply (for example, an admin deleted the level). You can show `detail` if you like.
   - Minutes count on the day the child played (WIB), so the streak stays right. Minutes older than 7 days are dropped, but the level still completes.
   - Replace your cached courses and progress with `courses` and `progress` from the response.
4. **Online but flaky:** you can always use the queue, even when online. Or call `/complete` with a `clientId` and queue it if the call fails; the same `clientId` can't be counted twice.

## Judge Mode ("Jadi Hakim")

It unlocks when every level of a course is completed (`judgeUnlocked` on the course). Each course has 3 cases.

`GET /courses/{courseId}/judge` → **200** (or **403** `Selesaikan semua level di kursus ini dulu untuk membuka Mode Hakim!`):

```json
{ "courseId": 2, "cases": [ { "id": 4, "position": 1, "title": "Meja Penuh Coretan", "scenario": "...",
    "options": [ { "text": "...", "correct": false }, { "text": "...", "correct": true }, ... ],
    "explanation": "...", "keyPointCount": 3, "bestStars": 0 } ] }
```

Flow: show the scenario, the child picks one of the 4 verdicts, grade it in the app (`correct`), and show `explanation`. Then:
- **Online with tokens left:** ask "Kenapa?" and let the child write 1–3 sentences (max 500 characters). Send:

  ```json
  POST /judge/{caseId}/answer
  { "verdict": 1, "mode": "FULL", "reasoning": "Meja itu milik bersama..." }
  ```

  **200**:

  ```json
  { "stars": 3, "bestStars": 3, "verdictCorrect": true, "graded": true,
    "pointsCovered": 3, "points": [ { "text": "Meja sekolah adalah fasilitas milik bersama...", "covered": true } ],
    "feedback": "Hebat sekali, alasanmu...", "note": null, "tokensLeft": 6, "tokensMax": 7 }
  ```

  It costs 1 Token Hakim and takes 1–5 s, so show a "Hakim sedang menilai..." state. Show `feedback` and the key points with a tick or cross.
  If the AI is unavailable, the response is still 200 with `graded: false`, verdict-only stars, a `note` that says no token was used, and `points: []`.
- **Offline, or out of tokens ("Mode Offline"):** skip the reasoning. Online, send `{ "verdict": 1, "mode": "VERDICT_ONLY" }` (no token, at most 1 star). Offline, queue a `JUDGE_VERDICT` event for `/sync`. The child can come back online later and play the case again with reasoning for more stars.
- Errors: blank reasoning → **422** `Tulis alasanmu dulu ya` (`field: "reasoning"`); too long → **422** `Alasan maksimal 500 karakter`; bad verdict → **422** `field: "verdict"`; out of tokens → **403** with `field: "tokens"` (then offer verdict-only); unknown case → **404** `Kasus tidak ditemukan`.
- The key points are not in the case list or the bundle. They appear only after an AI-graded answer.

## Leaderboard

`GET /leaderboard` → the top 20 by total stars (ties: whoever reached the total first), plus the caller:

```json
{ "entries": [ { "rank": 1, "displayName": "Dimas P.", "totalStars": 34, "isMe": false } ],
  "me": { "rank": 6, "displayName": "Budi S.", "totalStars": 18 } }
```

- `me.rank` is `null` until the user has a star. Names are first name plus initial; there are no emails or ids.
- This needs a connection. Offline, show the last copy with "terakhir diperbarui ...".

### POST /chat

```json
{ "query": "Apakah penumpang motor wajib pakai helm?", "voice_mode": false }
```

Note: this body is **snake_case** (`voice_mode`), unlike the rest of the API.

The response is a **streamed `text/plain`** body (not JSON). Read it incrementally with OkHttp `response.body!!.source()` and append text as it arrives. Don't use `.string()`. `voice_mode: true` returns short plain-text answers suited to on-device TTS.

What to expect:
- Answers are plain text (no markdown), in simple Indonesian for young learners. Show them as-is.
- The first answer can take 1–3 s to start. Show a typing indicator until the first bytes arrive.
- Questions outside the lessons start with a fixed line `Catatan: ... informasi umum ya.` Questions that aren't about law at all are politely redirected to a lesson topic.
- If the model fails, the stream still returns 200 with a short Indonesian apology (`Maaf, Legaloo belum bisa menjawab sekarang...`). If it breaks partway, the text ends with `Maaf, jawabannya terputus. Coba tanya lagi ya.` So there's no error JSON to parse on this endpoint.

## Content can change (admin website)

Admins can add, edit, reorder and delete courses, levels and steps at any time. For the app this means:
- Don't cache lessons across app launches without refetching. Treat `GET /courses` as the source of truth for the course map.
- A level's `id` is its position. When an admin inserts or deletes a level, later levels shift by one. Always use the ids from the latest `GET /courses` response.
- Step `kind` is `READ`, `EXAMPLES`, `QUIZ` or `SPOT` today. If the app ever receives a kind it doesn't know (a future game step), **skip that step** instead of crashing. The backend only allows new kinds after the app supports them, but older app versions will still be installed.
- An `illustration` key the app doesn't know means "no picture", as before.

`GET /me` now also returns `"role": "LEARNER" | "ADMIN"`. The app can ignore it.

## Demo accounts

| Email | Password | State |
|---|---|---|
| `budi@legaloo.id` | `legaloo123` | Budi Santoso: course 1 levels 1–2 done (level 3 active), all of course 2 done (Judge unlocked), 18 stars (rank 6), 7-day streak (7 tokens), 6/10 minutes today |
| `siti.rahma@gmail.com` | `hukum2026` | Siti Rahmawati: fresh account, no progress |

The seed also adds 8 fictional learners for the leaderboard (they can't log in). Replaying course 2 level 5 (PRACTICE, 2 stars) with 3/3 moves Budi from rank 6 to rank 5.

The backend team re-runs `db/seed.sql` on the morning of the demo, which resets both accounts. Any account registered while testing stays in the database.

## Quick test from a terminal

```sh
B=https://legaloo-backend.vercel.app
T=$(curl -s -X POST $B/auth/login -H 'content-type: application/json' \
  -d '{"email":"budi@legaloo.id","password":"legaloo123"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
curl -s $B/courses -H "authorization: Bearer $T"
```
