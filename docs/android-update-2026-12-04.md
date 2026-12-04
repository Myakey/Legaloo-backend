# Legaloo app update, 4 December 2026: what the Android app must change

One file for the frontend team. It covers everything the backend changed in response to the app's gamification update (`docs/gamifikasi/PROMPT-backend.md` in `Legaloo-App`). The older reference `docs/android-handover.md` still describes the endpoints that did not change.

- **Base URL:** `https://legaloo-backend.vercel.app`
- **Database:** production is already migrated and seeded. The backend goes live with the next Vercel deploy; check `GET /health` and this checklist before you switch the flag.
- All endpoint paths and fields below were checked against the server's own OpenAPI schema (`/docs` on the server).

## Checklist

| # | What to do in the app | Section |
|---|---|---|
| 1 | Send the Bearer token with **`POST /chat`** too. Without one it now returns 401 | [1](#1-chat-needs-a-login-breaking) |
| 2 | Set `GamificationApi.ENABLED = true` and connect `CoinWallet` to `GET /me/wallet` | [2](#2-wallet-coins-borders-bio) |
| 3 | Take coins from the server's responses (`coinsEarned`, `coinsBalance`). Stop computing coins in `CoinRules` except for an offline preview | [3](#3-coins-in-existing-responses) |
| 4 | Load the shop from `GET /store/borders`, buy with `POST /store/borders/{id}/buy` | [4](#4-border-shop) |
| 5 | Save the bio and the border with `PATCH /me/profile`. Move the phone's bio once with `POST /me/wallet/import` | [5](#5-profile-bio-and-border) |
| 6 | **Delete `data/LocalLevels.kt`**: the practice level now comes from the server | [6](#6-practice-level-in-sd-bab-1) |
| 7 | Find the exam by `unitKind == "EXAM"`, **not** by level id 5 (SD bab 1's exam is now level 6) | [6](#6-practice-level-in-sd-bab-1) |
| 8 | Draw the `CLASSROOM` DRAG scene and the `DROP_IN` / `MESSY` reactions from server data (the app already can) | [6](#6-practice-level-in-sd-bab-1) |
| 9 | Remove the local SharedPreferences copies of coins, owned borders and bio once the server copy is loaded | [7](#7-moving-from-phone-data-to-the-server) |

Nothing else changed: old fields keep their meaning, and every new response field is optional, so a version without these changes keeps running (except the chat, see 1).

## Conventions (unchanged)

- JSON is camelCase, enums are uppercase strings. Parse with `Json { ignoreUnknownKeys = true }`.
- Every endpoint except `POST /auth/register`, `POST /auth/login` and `GET /health` needs `Authorization: Bearer <token>`.
- Every error body is `{ "detail": "<Indonesian message>", "field": "<name>" | null }`. Show `detail` as it is.
- On **401** (`Sesi berakhir, silakan masuk lagi`), clear the token and go to login.
- The wallet, shop and profile endpoints need a login but **no jenjang**. Content endpoints still answer 409 `field: "educationLevel"` for an account without one.

## 1. Chat needs a login (BREAKING)

`POST /chat` now needs the Bearer token, so nobody can use up the Gemini quota without an account. Any signed-in account works (no jenjang needed).

```http
POST /chat
Authorization: Bearer <token>
Content-Type: application/json

{ "query": "Apakah penumpang motor wajib pakai helm?", "voice_mode": false }
```

- The body is still **snake_case** (`voice_mode`), unlike the rest of the API.
- No token or an expired one → **401** JSON `{"detail": "Sesi berakhir, silakan masuk lagi", "field": null}`. Check the status code **before** reading the stream; on 401, go to login as usual.
- Otherwise unchanged: a streamed `text/plain` body, read with `response.body!!.source()`. A blank query → 422.
- Hide or disable "Tanya Legaloo" on screens shown before login.

## 2. Wallet (coins, borders, bio)

```http
GET /me/wallet
```

```json
{
  "coins": 480,
  "ownedBorders": ["solid_blue", "gradient_sunset"],
  "equippedBorder": "gradient_sunset",
  "bio": "Kelas 5, ingin jadi hakim!",
  "weeklyStreak": 3,
  "coinMultiplier": 1.5
}
```

| Field | Type | Meaning |
|---|---|---|
| `coins` | Int | balance, never negative |
| `ownedBorders` | List<String> | border ids, in purchase order |
| `equippedBorder` | String? | null = no border |
| `bio` | String | `""` when empty, max 120 characters |
| `weeklyStreak` | Int 0–5 | streak days counted since Monday (WIB). Use it for the 5 dots on the coin card |
| `coinMultiplier` | Double | 1.0, 1.5 or 2.0: what coins earned today are multiplied by |

The first call that touches the wallet (this one, or any request that earns stars) creates it. See section 7 for what a new wallet starts with.

## 3. Coins in existing responses

The server computes coins, and its numbers are the ones that count. The rules are the same as `CoinRules`:

- coins = (new best stars − stars already paid for that source) × 10 × multiplier, rounded half up. Replaying for the same or fewer stars gives 0.
- weekly streak = `min(streakCount, ISO weekday today in WIB (Monday = 1), 5)`, using the streak **after** this play. Multiplier: ×1 (0–2), ×1.5 (3–4), ×2 (5).
- One source per level (`level:<courseId>:<levelId>`) and per Judge case (`judge:<caseId>`). Each source pays out at most 3 stars' worth in total, so a retry with the same `clientId`, a re-sent request or a re-synced event is never paid twice.
- Reading units (INTRO, ILLUSTRATED, ADVANCED) give 0 stars, so 0 coins.

These responses gained three optional fields:

| Endpoint | Fields added |
|---|---|
| `POST /courses/{courseId}/levels/{levelId}/complete` | `coinsEarned`, `coinMultiplier`, `coinsBalance` |
| `POST /courses/{courseId}/levels/{levelId}/exam` | `coinsEarned`, `coinMultiplier`, `coinsBalance` |
| `POST /judge/{caseId}/answer` | `coinsEarned`, `coinMultiplier`, `coinsBalance` |
| `POST /sync` | each `results[i]`: `coinsEarned`, `coinMultiplier` (null when 0 coins); root: `coinsBalance` |

```json
// POST /courses/101/levels/5/complete  {"correctCount": 3, "minutesSpent": 2, "clientId": "…"}
{ "course": { … }, "progress": { … }, "stars": 3, "bestStars": 3,
  "coinsEarned": 60, "coinMultiplier": 2.0, "coinsBalance": 160 }

// POST /sync
{ "results": [
    { "clientId": "…", "status": "APPLIED", "stars": 2, "coinsEarned": 40, "coinMultiplier": 2.0, "detail": null },
    { "clientId": "…", "status": "DUPLICATE", "stars": null, "coinsEarned": 0, "coinMultiplier": null, "detail": null } ],
  "courses": [ … ], "progress": { … }, "coinsBalance": 200 }
```

What to do with them:

- Play `CoinRewardOverlay` with `coinsEarned` (skip it when 0) and the streak bonus label from `coinMultiplier` (show it only when > 1).
- Set the wallet to `coinsBalance`. Don't add coins up on the device.
- For a synced event the multiplier is the one when the sync arrives, not when the child played.
- Offline you may show a preview with `CoinRules`, but replace it with the server's numbers after `/sync`.
- A retry of a `/complete` that was already applied (same `clientId`) returns `coinsEarned: 0` with the current `coinsBalance`.

## 4. Border shop

```http
GET /store/borders
```

```json
[ { "id": "solid_blue", "name": "Biru Legaloo", "price": 100, "tier": "SIMPLE",
    "style": { "type": "solid", "color": "#1F4FA3" }, "owned": true },
  { "id": "gradient_sunset", "name": "Senja", "price": 350, "tier": "GRADIENT",
    "style": { "type": "gradient", "colors": ["#FAB826", "#F0629B", "#7B4FB8", "#FAB826"] }, "owned": false },
  { "id": "pattern_stars", "name": "Malam Berbintang", "price": 500, "tier": "PATTERN",
    "style": { "type": "stars", "base": "#1B2A4E", "accent": "#3A5BA8", "star": "#FAB826" }, "owned": false } ]
```

- Only the borders on sale, in shop order. Today it's the same 6 as `BorderCatalog` (`solid_blue` 100, `solid_red` 150, `solid_green` 200, `gradient_sunset` 350, `gradient_rainbow` 450, `pattern_stars` 500).
- An admin can rename a border, change its price or take it off sale. Show names and prices from this list, and keep drawing by `id` (the id never changes) or from `style`.
- A border taken off sale disappears from the shop, but whoever owns it keeps it and can still wear it (it stays in `ownedBorders`).

```http
POST /store/borders/{id}/buy        (no body)
```

Success → **200** with the wallet (section 2). Errors:

| Case | Status | `field` | `detail` |
|---|---|---|---|
| unknown id, or not on sale | 404 | `border` | `Bingkai tidak ditemukan` |
| already owned | 409 | `owned` | `Kamu sudah punya bingkai ini.` |
| not enough coins | 409 | `coins` | `Koinmu kurang N.` (N = coins missing) |

Show `Koinmu kurang N.` from the server even though the app already greys out the BELI button: the balance can change on another device. Two taps at once can't spend the same coins twice; the server serializes purchases.

## 5. Profile (bio and border)

```http
PATCH /me/profile
{ "bio": "Kelas 5, ingin jadi hakim!", "equippedBorder": "solid_blue", "clearBorder": false }
```

- Every field is optional; send only what changed. Success → **200** with the wallet.
- `bio`: trimmed by the server, may be `""`, at most 120 characters → else **422** `field: "bio"` `Biodata maksimal 120 karakter`.
- `equippedBorder`: must be owned → else **403** `field: "equippedBorder"` `Beli bingkai ini dulu sebelum dipakai.`
- `clearBorder: true` takes the border off ("Tanpa bingkai"). It wins over `equippedBorder`.

```http
POST /me/wallet/import
{ "bio": "bio saved on the phone" }
```

A one-time move of the bio kept in SharedPreferences. The server sets it only while its own bio is still empty; otherwise it keeps its value and just returns the wallet. Same 120-character rule. Call it once after login when the phone has a bio and `GET /me/wallet` returns `"bio": ""`.

The name, email and photo are unchanged: the photo stays on the phone, and name/email can't be edited yet.

## 6. Practice level in SD bab 1

SD bab 1 (course `101`, "Mengenal Aturan dan Hukum") now has **6** levels on the server:

| `id` | `unitKind` | `type` | Title |
|---|---|---|---|
| 1 | `INTRO` | LESSON | Apa Itu Aturan? |
| 2 | `ILLUSTRATED` | LESSON | Aturan Ada di Mana-Mana |
| 3 | `QUIZ` | PRACTICE | Kuis Singkat |
| 4 | `ADVANCED` | LESSON | Mengapa Kita Perlu Hukum? |
| **5** | **`PRACTICE`** | PRACTICE | **Ayo Praktik Aturan!** |
| **6** | `EXAM` | PRACTICE | Ujian Bab 1 |

Every other chapter still has 5 levels (exam = 5).

- **`unitKind` gains `PRACTICE`** (`UnitKind.PRACTICE` in `Models.kt`, label "Praktik", hand icon). It can appear in `/courses`, `/courses/{id}`, the lesson and `/content`.
- **Don't hard-code the exam as level 5.** Use `unitKind == "EXAM"` for the exam screen, `POST .../exam` and the result review. `/complete` on the exam still returns 400.
- **Delete `LocalLevels.kt`** and the local level id `-1000 - courseId`. The level, its stars and its lock now come from the server, and `GET /content` includes it for offline play.
- Lesson: `GET /courses/101/levels/5/lesson` → `type: "PRACTICE"`, `unitKind: "PRACTICE"`, steps = 1 `READ` (`modeLabel` `MODE PRAKTIK`, with `keyPoints`) + 3 `DRAG` (`modeLabel` `MODE MAIN`):
  1. `scene: "CLASSROOM"`, `item.id: "trash"` (bungkus jajan) → correct zone `sampah` (`DROP_IN`); wrong zones `MESSY`.
  2. `scene: "CLASSROOM"`, `item.id: "book"` (buku) → correct zone `rak` (`DROP_IN`).
  3. `scene: "CROSSING_STREET"`, `item.id: "rina"` → correct zone `zebra` (`SAFE_CROSS`), wrong zones `CAR_HONK`.
- `CLASSROOM` zones: bookshelf `x 0.02 w 0.25 y 0.18 h 0.6`, window `x 0.37 w 0.26 y 0.06 h 0.34`, under the desk `x 0.35 w 0.3 y 0.62 h 0.2`, bin `x 0.74 w 0.24 y 0.5 h 0.4`. `item.id` picks the picture: `trash` = snack wrapper, `book` = book, anything else = a child. Draw the zones from the step's data, not from constants: an admin can author new DRAG steps in either scene.
- Finish it like unit 3: `POST /courses/101/levels/5/complete` with `{ "correctCount": 0-3, "hintsUsed": n, "minutesSpent": n, "clientId": "…" }`. Stars use the PRACTICE rule: 3/3 → 3, 2/3 → 2, else 1; any hint caps at 2. Show the star result screen and the coin animation.
- **The exam (level 6) is `LOCKED` until level 5 is `COMPLETED`.** The server enforces it now (opening it → 403 `Selesaikan level sebelumnya dulu ya!`), so remove the app's display-only lock.
- `course.maxStars` for SD bab 1 is **9** (quiz + practice + exam). `progress.currentUnitNumber` can be **6** in that chapter.
- Learners who passed the bab 1 exam before this update keep it: their result moved with the exam to level 6 and stays `COMPLETED`. Level 5 is `ACTIVE` for them (worth up to 3 more stars and coins), and their later chapters stay open.

## 7. Moving from phone data to the server

The server never trusts coin numbers from the app, so:

- **Coins:** a new wallet starts with **10 coins per star the account already has** (levels + Judge cases), with no multiplier, once. These stars count as paid, so they never pay again. Coins counted on the phone are not imported.
- **Borders:** borders bought on the phone are **not** moved. The child can buy them again with the coins from the stars above.
- **Bio:** moved once with `POST /me/wallet/import` (section 5).
- **Practice level stars kept on the phone** are not imported. The child plays level 5 again to record them (the server pays its coins then).

After the first successful `GET /me/wallet`, treat the server as the source of truth and drop the local `CoinWallet` values for that account. Please tell users in the release notes that coins were recalculated from their stars.

The demo account `budi@legaloo.id` / `legaloo123` has 10 stars, so its wallet starts with **100 coins**, exactly enough for `solid_blue`. A demo reset puts it back to that state.

## 8. Endpoint reference (all app endpoints, checked against OpenAPI)

| Method | Path | Auth | Body | Response | Status |
|---|---|---|---|---|---|
| GET | `/health` | – | – | `{status}` | |
| POST | `/auth/register` | – | `{name, email, password, educationLevel}` | `{token, user}` (201) | |
| POST | `/auth/login` | – | `{email, password}` | `{token, user}` | |
| GET | `/me` | Bearer | – | `{id, name, email, educationLevel, dailyGoalMinutes, role}` | |
| PUT | `/me/education-level` | Bearer | `{educationLevel}` | `{id, name, email, educationLevel}` | |
| GET | `/me/progress` | Bearer | – | `UserProgress` | |
| GET | `/me/wallet` | Bearer | – | `Wallet` | **new** |
| PATCH | `/me/profile` | Bearer | `{bio?, equippedBorder?, clearBorder?}` | `Wallet` | **new** |
| POST | `/me/wallet/import` | Bearer | `{bio}` | `Wallet` | **new** |
| GET | `/store/borders` | Bearer | – | `StoreBorder[]` | **new** |
| POST | `/store/borders/{id}/buy` | Bearer | – | `Wallet` | **new** |
| GET | `/courses` | Bearer | – | `Course[]` | `PRACTICE` unit |
| GET | `/courses/{courseId}` | Bearer | – | `Course` | `PRACTICE` unit |
| GET | `/courses/{courseId}/levels/{levelId}/lesson` | Bearer | – | `Lesson` | |
| POST | `/courses/{courseId}/levels/{levelId}/complete` | Bearer | `{attempts?, correctCount?, hintsUsed?, correct?, minutesSpent, clientId?}` | `{course, progress, stars, bestStars, coins…}` | + coins |
| POST | `/courses/{courseId}/levels/{levelId}/exam` | Bearer | `{answers: [Int?], minutesSpent}` | `ExamResult` | + coins |
| GET | `/courses/{courseId}/judge` | Bearer | – | `{courseId, cases}` | |
| POST | `/judge/{caseId}/answer` | Bearer | `{verdict, mode: FULL\|VERDICT_ONLY, reasoning?}` | `JudgeAnswerResponse` | + coins |
| GET | `/leaderboard` | Bearer | – | `{entries, me}` | |
| GET | `/content` | Bearer | – (`If-None-Match`) | `ContentBundle` / 304 | includes the practice level |
| POST | `/sync` | Bearer | `{events: [LEVEL_COMPLETE\|JUDGE_VERDICT]}` | `{results, courses, progress, coinsBalance}` | + coins |
| POST | `/chat` | **Bearer** | `{query, voice_mode}` | streamed `text/plain` | **now needs login** |

`levelId` is the level's position in its course (= `LevelNode.id`). Note that `PUT /me/education-level` returns only `{id, name, email, educationLevel}`, not the full `/me` body (an older doc said otherwise).

## 9. Quick test from a terminal

```sh
B=https://legaloo-backend.vercel.app
T=$(curl -s -X POST $B/auth/login -H 'content-type: application/json' \
  -d '{"email":"budi@legaloo.id","password":"legaloo123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s $B/me/wallet -H "authorization: Bearer $T"                  # coins 100, ownedBorders []
curl -s $B/store/borders -H "authorization: Bearer $T"              # 6 borders
curl -s -X POST $B/store/borders/solid_blue/buy -H "authorization: Bearer $T"   # coins 0, ownedBorders [solid_blue]
curl -s -X PATCH $B/me/profile -H "authorization: Bearer $T" -H 'content-type: application/json' \
  -d '{"equippedBorder":"solid_blue","bio":"Kelas 5"}'
curl -s $B/courses/101 -H "authorization: Bearer $T"                # 6 levels, unitKind PRACTICE at id 5
curl -s -o /dev/null -w '%{http_code}\n' -X POST $B/chat -H 'content-type: application/json' \
  -d '{"query":"Halo","voice_mode":false}'                          # 401 without a token
curl -N -X POST $B/chat -H "authorization: Bearer $T" -H 'content-type: application/json' \
  -d '{"query":"Apakah penumpang motor wajib pakai helm?","voice_mode":false}'   # streams an answer
```

These change Budi's account. Ask the backend team to reset the demo accounts afterwards.
