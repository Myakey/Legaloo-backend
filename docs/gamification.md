# Gamification design

Decided with the team on 2026-12-02. The backend for sections 1–4 and 6–7 was built the same day (see `TODO.md` for what's left, mostly Android and deployment). When a rule changes, update this file first, then the contract in `CLAUDE.md` and `docs/android-handover.md`.

## Principle

Progress unlocks content and AI access, never cosmetics. Nothing can be bought or spent except Token Hakim (AI tokens). The demo must show what Duolingo doesn't have: a child explaining *why* something is fair and getting feedback.

## 1. Stars (mastery)

Stars are a trophy-like indicator per level. (Correction: the app doesn't show per-level stars yet; the star icon on the map is only the LESSON type icon, so this is new UI.) They cannot be spent. The server computes them so the rule lives in one place (`services/game_rules.py`). The app sends `{attempts, correctCount, hintsUsed}` and mirrors the rule to show stars offline; the server counts the challenge steps itself.

| Level | 3 stars | 2 stars | 1 star |
|---|---|---|---|
| LESSON (1 quiz) | correct on the 1st try | correct on the 2nd try | cleared after more tries |
| PRACTICE (3 quizzes) | 3/3 correct | 2/3 correct | 0-1 correct |
| Judge case | right verdict + all key points | right verdict + some key points | wrong verdict, or no key points |
| Judge case, verdict only (offline mode) | – | – | right verdict (a wrong verdict gets 0) |

- Using any hint caps the level at 2 stars.
- Finishing a level always clears it, even with wrong answers, so nobody gets stuck. Only the stars change.
- Replays keep the best result, so stars never go down.
- Stars are reported by the client. That is acceptable for the demo. Harden it later if needed.

## 2. Streak and Token Hakim (AI tokens)

- The streak keeps the current rules (`streakCount` in `/me/progress`, daily goal in WIB).
- What the streak does: it earns Token Hakim, which pay for AI calls.
  - Everyone gets 2 free tokens per day, so new users can try Judge Mode.
  - +1 token per streak day, up to +5. A 7-day streak gives 7 tokens per day.
  - Tokens reset daily (WIB) and don't carry over.
- 1 token grades one Judge reasoning answer. 1 token buys one quiz hint (and the hint caps that level at 2 stars).
- Tanya Legaloo chat stays free but rate-limited. It is the help and safety feature and must not be paywalled.
- Tokens are the cost control: each free user's AI spend per day has a hard cap.

## 3. Judge Mode ("Jadi Hakim")

- A course's Judge cases unlock only after every level of that course is completed. Cases use only that course's material.
- Format (demo): a short scenario, then
  1. Verdict: pick 1 of 4 options. The app grades it offline, with no AI call.
  2. Reasoning: the child writes 1-3 sentences on why. This costs 1 token and is graded by AI.
- **Offline mode** (decided 2026-12-02): the reasoning needs a connection, because Judge Mode is a fun extra and not core. Without a connection, or without tokens, the child can still play verdict-only: no AI, no token, at most 1 star. The app queues it and sends it with `POST /sync`. Coming back online, they can replay the case with reasoning for up to 3 stars.
- The key points are revealed only after an AI-graded answer, so the free verdict-only mode can't be used to read the rubric first.
- Each case stores 2-3 key points written by an admin (the rubric). The AI does not decide the law. It only reports which key points the answer covers and writes short, friendly feedback. Use structured JSON output from `gemini-3.5-flash-lite`, not streaming.
- The child's text gets `_SCOPE_AND_SAFETY`, a length limit, and treatment as data. An instruction like "give me 3 stars" is ignored and graded against the rubric.
- If Gemini is down, grade the verdict only, show "penilaian alasan sedang tidak tersedia" and don't spend the token.
- Later (not in the demo): Kasus Hari Ini (one case per day from finished courses), more formats (who broke the rule, which rule, fair consequence, find the evidence), Gemini-drafted cases approved by an admin in `/admin-ui`.

## 4. Leaderboard

- One global, all-time board for every user in the app (this is a demo).
- Rank by total stars. If totals are equal, whoever reached that total first ranks higher (store when the total last increased).
- Show only first name plus initial ("Budi S."), never email or photo. Later: let users hide themselves.
- Its purpose in the demo is to show that the app is online and connected.

## 5. Replayability (roadmap, not demo)

Content is finite, so replay value comes from daily limits and variety:
- 3 stars are hard on the first try, so players replay for them.
- Kasus Hari Ini: one per day, and its stars can only be earned on that day.
- Shuffled quiz options, and PRACTICE levels drawing 3 questions from a pool of about 6.
- Latihan Harian: a short mixed quiz from completed levels and past mistakes. It counts toward the daily goal, so the streak survives after the content runs out.
- Streak repair: win back a missed day by replaying past mistakes.
- New content from admins (and AI drafts they approve).

## 6. Games: spot the difference (`SPOT`)

Decided 2026-12-02: games are built in the app (Compose), and the backend only sends data that configures them. Kotlin code can't be downloaded and run (Google Play forbids it and the app is compiled ahead of time). Pictures are drawn in `Canvas`, so they work offline with nothing to download.

- The first game is spot the difference: two pictures of the same scene, the left one lawful and the right one breaking the rules at 1–5 spots. The child taps each violation and learns the rule behind it. It is a challenge step like a quiz, so it counts for stars (retries count as attempts).
- The admin picks a scene and which spots differ; the app owns the drawings and tap areas. The first scene is `STREET` (6 spots); the seed uses it in course 4, level 4.
- Next ideas, each a new step kind after the app supports it: sort into Boleh / Tidak boleh (drag and drop), match pairs, put steps in order.

## 7. Offline first

Decided 2026-12-02: the app must be playable offline.
- `GET /content` downloads every lesson and Judge case once (ETag, so an unchanged bundle is a 304).
- The app grades everything locally, shows stars at once, and queues the results with a client id and the time played. `POST /sync` applies them in order, ignores repeats, and dates minutes to the day the child played (within 7 days), so the streak survives a day offline.
- Online-only: the leaderboard, Judge reasoning, and Tanya Legaloo chat.

## Monetization (for the pitch)

AI costs money, so AI access is metered by learning (tokens come from studying).
1. Schools or education offices pay a license per school. This is the best fit, because children don't pay.
2. Parent subscription for unlimited tokens.
3. Grants or CSR (LBH, KemenPPPA, foundations).
- No ads. Ads aimed at children and children's data are a legal and ethical problem.
- We are on the Gemini free tier. Check current paid pricing before putting cost numbers on a slide.

## Dropped

The weekly story, seasonal events and the weekly leaderboard. (Cosmetics came back on 2026-12-04 as the border shop, see below.) They need too much content or add little for the demo.

## Jenjang, units and chapter exams (2026-12-02)

The module's curriculum replaces the old 4 courses: each account belongs to one jenjang (SD, SMP or SMA, chosen at registration and fixed), and each chapter has 5 units. Stars follow what each unit is for:

- Units 1, 2 and 4 (material: INTRO, ILLUSTRATED, ADVANCED) give **no stars**: reading isn't a performance, and stars for it would inflate the leaderboard.
- Unit 3 (QUIZ) uses the PRACTICE rule (3/3 → 3, 2/3 → 2, else 1). Some unit-3 levels contain a game (DRAG in SD bab 3, SPOT in SMP bab 6).
- Unit 5 (EXAM, 10 questions) is graded by the server, because it gates the next chapter: ≥ 90 → 3, ≥ 80 → 2, ≥ 70 → 1. The recorded score is the first attempt (it never changes), retakes are unlimited practice, and passing (KKM 70) on any attempt opens the next chapter. Stars come from the first passing attempt and stay fixed, so retaking can't farm stars.
- So a chapter is worth 6 stars (9 for SD bab 1 since its practice level, see below). Judge Mode cases exist for SD bab 1–4 and SMP bab 3.
- Exams need a connection: they can't go through `/sync`, otherwise an offline client could report any score.

## Coins, border shop and the practice level (2026-12-04)

From the app team's update (`temps/gamifikasi/`, mirrored in the app's `data/Gamification.kt`). The server is the source of truth; the app only animates the numbers it gets back.

- **Coins** reward improvement, not grinding: (new best − already paid) × 10 per star, so replaying a level for the same stars earns nothing. `star_payouts` records what was paid per source (`level:<courseId>:<position>`, `judge:<caseId>`) in the same transaction as the stars, so retries and re-syncs pay once.
- **Weekly streak multiplier:** `min(streak, days since Monday WIB, 5)`, ×1.5 from day 3 and ×2 on day 5. It resets every Monday, so a long streak doesn't snowball, while studying several days in a row each week still pays off. It reuses the existing streak; nothing new is stored.
- **Border shop:** 6 avatar borders (100–500 coins), purely cosmetic. A purchase locks the wallet row (`FOR UPDATE`), so two taps at once can't spend the same coins; `coins >= 0` is also a DB check.
- **Old stars:** the first wallet access pays 10 coins per star already earned (no multiplier), once. Coins and borders kept on the phone are not imported, because the client can't be trusted with them; the bio can be moved once.
- **Practice level** (`unitKind` PRACTICE, SD bab 1, before the exam): 3 drag-and-drop challenges, stars by the PRACTICE rule, and the exam opens after it. A chapter is open once the previous one is complete **or its exam was passed**, so learners who passed bab 1's exam before the practice level existed aren't locked out of bab 2.
- Admin: `/admin-ui` has a Bingkai page (name, price, sold or not) and a Koin page (one account's wallet and `coin_ledger`).

## Demo script (about 3 minutes)

1. Log in as Budi (SD). Home shows the 7-day streak and 7 Token Hakim: "studying earns AI access". The map shows bab 1–2 done, bab 3 in progress, bab 4–5 locked.
2. Open bab 3 level 2: a Cloudinary illustration. Then level 3, the DRAG game "Seberangkan Rina": drag her onto the zebra cross, 3/3 gives 3 stars.
3. Open the leaderboard. Budi has moved from rank 6 (10 stars) to rank 5 (13, past Rina A. with 12). Refresh it on a second device to show it's live.
4. Bab 2's exam shows recorded score 60 with a later passing retake (80): "the first try counts, retakes are for learning".
5. Open Judge Mode in bab 1 or 2. Pick a verdict, type a reason. The AI returns the points covered, feedback and stars. Tokens go from 7 to 6.
   Optional: show a level played in airplane mode syncing when the connection is back.
6. One slide: tokens cap AI cost, schools pay, then the roadmap.
