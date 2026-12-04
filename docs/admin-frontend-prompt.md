# Prompt: build the Legaloo admin website (Next.js)

> **Note (2026-12-02):** the admin website was built as the static page `/admin-ui` instead, and the API has since gained jenjang (`educationLevel` on courses, ordering per jenjang, archive via `isActive`), `objectives`/`legalBasis`, `unitKind` on levels, and the step kinds IMAGE, CASE and DRAG. This prompt predates those; the current admin contract is in `CLAUDE.md` ("Admin contract") and `GET /admin/meta`.
>
> **Note (2026-12-04):** unit kind `PRACTICE` (0–2 material steps, then exactly 3 challenges; picked by hand, placed before the exam), DRAG scene `CLASSROOM` with reactions `DROP_IN` and `MESSY`, and the shop admin: `GET /admin/borders`, `PATCH /admin/borders/{id}` `{name?, price?, active?, sort?}`, `GET /admin/coins?email=` (wallet + latest 200 `coin_ledger` rows). `/admin-ui` has the Bingkai and Koin pages.

> **Status:** the admin website now ships with the backend as a static page at `/admin-ui`
> (`src/legaloo/static/admin.html`). This brief is kept as the API reference and for a future
> Next.js rewrite. One addition since it was written: `PUT .../steps` accepts an optional `type`
> so a level can switch between LESSON and PRACTICE together with its new steps.

Paste everything below the line into an AI coding assistant (Claude Code, v0, Cursor…) in an
**empty folder** for the new admin project. It describes the finished backend API exactly, so
the assistant doesn't need to read the backend repo. Keep it in sync with `CLAUDE.md` →
"Admin contract" when the API changes.

---

## What to build

A web admin for **Legaloo**, a Duolingo-style Android app that teaches basic Indonesian law to
children. Content editors (teachers, not developers) use this website to **create, edit, reorder
and delete** the learning content: courses → levels → lesson steps. The Android app reads the
same content from the backend, so a change here shows up in the app right away.

The backend already exists (FastAPI). **Do not build a database or business logic.** Every
read and write goes through the HTTP API described below. The backend validates everything and
returns Indonesian error messages pointing at the exact field.

**UI language: Bahasa Indonesia** (labels, buttons, empty states, confirmations). Code and
comments in English.

## Tech stack

- Next.js (App Router), TypeScript (strict), Tailwind CSS, shadcn/ui.
- React Hook Form + Zod for forms. Zod mirrors the backend rules for instant feedback, but the
  **backend is the source of truth**: always show its 422 errors too.
- dnd-kit for drag-and-drop reordering (courses, levels, steps, quiz options).
- `fetch` from the server only (see Auth). No extra state library is needed; use
  `revalidatePath` / `router.refresh()` after mutations.
- Env: `LEGALOO_API_URL` (e.g. `https://legaloo-backend.vercel.app`, or `http://localhost:8000`
  in development).

## Auth and security (important)

- Login form → a Next.js **server action / route handler** calls `POST {API}/auth/login`, then
  `GET {API}/me` with the token. If `role !== "ADMIN"`, show "Akun ini bukan admin" and don't log in.
- Store the JWT in an **httpOnly, secure, sameSite=lax cookie** (expires in 30 days). Never put
  the token in `localStorage` or client JS.
- All API calls happen **server-side** (server components, server actions or a
  `/api/proxy/[...path]` route handler that adds `Authorization: Bearer <cookie>`). Then the
  browser never talks to the backend directly and no CORS is needed. (The backend also supports
  CORS via its `CORS_ORIGINS` setting, if a client-side call is ever unavoidable.)
- `middleware.ts` sends any unauthenticated request to `/login`.
- Any **401** from the API → clear the cookie and redirect to `/login`. A **403** means the
  account isn't an admin (or was demoted) → same.

## API reference

Base: `LEGALOO_API_URL`. JSON is **camelCase**. Every `/admin/*` call needs
`Authorization: Bearer <token>`.

**Error body (always):** `{"detail": "<Indonesian message>", "field": "<dotted path>" | null}`.
`field` is a path into the request body, for example `title`, `position`, `steps`,
`steps.1.content.options` or `steps.0.content.examples.2.illustration`. Map it to the matching
form input and show `detail` under it. If no input matches (or `field` is null), show `detail`
in a toast or form-level alert. Status codes: 401 not logged in, 403 not an admin, 404 not
found, 422 invalid data, 500 server error.

### Auth

- `POST /auth/login` `{email, password}` → `{"token": "...", "user": {"id","name","email"}}`.
  Wrong credentials → 401 `"Email atau kata sandi salah"`.
- `GET /me` → `{"id","name","email","dailyGoalMinutes","role"}`. `role` is `"LEARNER"` or `"ADMIN"`.

### Metadata, for building dropdowns and help text

`GET /admin/meta` →

```json
{"levelTypes":["LESSON","PRACTICE"],"stepKinds":["READ","EXAMPLES","QUIZ","SPOT"],
 "modeLabels":{"READ":"MODE BACA","EXAMPLES":"MODE BACA","QUIZ":"MODE KUIS","SPOT":"MODE MAIN"},
 "exampleTones":["GOOD","BAD"],
 "illustrations":[{"key":"CROSSING_GREEN","description":"Lampu penyeberangan hijau, tidak ada mobil"},
                  {"key":"CROSSING_RED_CAR","description":"Lampu penyeberangan merah, ada mobil datang"}],
 "scenes":[{"key":"STREET","description":"Jalan raya dengan zebra cross, lampu pejalan kaki dan motor",
            "spots":[{"key":"PEDESTRIAN_LIGHT","description":"Anak menyeberang saat lampu pejalan kaki merah"}, ...]}],
 "rules":{"LESSON":"1-2 langkah READ/EXAMPLES, lalu tepat 1 tantangan (QUIZ atau SPOT) di akhir.",
          "PRACTICE":"Tepat 3 tantangan (QUIZ atau SPOT).",
          "QUIZ":"Tepat 4 pilihan jawaban, tepat 1 yang benar.",
          "SPOT":"Pilih 1 adegan dan 1-5 perbedaan. ...",
          "position":"Posisi level = nomor level di aplikasi (1, 2, 3, ...). Menyisipkan, menghapus atau mengurutkan ulang menggeser level lain.",
          "visibility":"Kursus tanpa level tidak tampil di aplikasi.",
          "delete":"Menghapus kursus atau level juga menghapus progres pelajar di sana."}}
```

Fetch this once and use it everywhere. **Never hard-code the illustration list**: new keys get
added on the backend when the app learns new drawings.

### Courses

- `GET /admin/courses` → list ordered by `number`:
  ```json
  [{"id":1,"number":1,"title":"Hak dan Kewajiban","unitNumber":2,"unitLabel":"KURSUS 1, UNIT 2","levelCount":5,"visibleToLearners":true}]
  ```
- `POST /admin/courses` `{"title":"...","unitNumber":1,"unitLabel":"optional"}` → **201** `AdminCourse`.
  The id and number are assigned automatically (new course goes last). `unitLabel` defaults to
  `"KURSUS <number>, UNIT <unitNumber>"`. A new course has no levels, so `visibleToLearners` is
  false. It works as a draft until its first level is added.
- `GET /admin/courses/{id}` → `AdminCourse`:
  ```json
  {"id":4,"number":4,"title":"Aturan Lalu Lintas","unitNumber":1,"unitLabel":"KURSUS 4, UNIT 1",
   "levelCount":4,"visibleToLearners":true,
   "levels":[{"position":1,"type":"LESSON","title":"Rambu dan Lampu Lalu Lintas","stepCount":3},
             {"position":2,"type":"LESSON","title":"Pakai Helm!","stepCount":2},
             {"position":3,"type":"LESSON","title":"SIM dan Batas Usia","stepCount":2},
             {"position":4,"type":"PRACTICE","title":"Latihan: Aturan Lalu Lintas","stepCount":3}]}
  ```
- `PATCH /admin/courses/{id}` `{"title"?, "unitNumber"?, "unitLabel"?}` → `AdminCourse`.
- `PUT /admin/courses/order` `{"courseIds":[3,1,2,4]}` (must contain **every** course id once) →
  course list, renumbered 1..n.
- `DELETE /admin/courses/{id}` → **204**. Also deletes its levels, steps and **every learner's
  progress in that course**. Remaining courses are renumbered.

### Levels

A level's `position` is its number in the app (1, 2, 3…), and it is also its id in URLs.
Positions never have gaps: inserting, deleting or reordering shifts the others. **After any
level mutation, re-read positions from the response** and don't keep old ones.

- `GET /admin/courses/{id}/levels/{position}` → `AdminLevel`:
  ```json
  {"courseId":4,"position":1,"type":"LESSON","title":"Rambu dan Lampu Lalu Lintas",
   "steps":[
    {"position":1,"kind":"READ","modeLabel":"MODE BACA","title":"Rambu dan Lampu Lalu Lintas","mascotMessage":"Ayo kita lanjut!",
     "content":{"paragraphs":["Jalan raya punya aturan supaya semua orang aman. ...","Lampu merah artinya berhenti, ..."]}},
    {"position":2,"kind":"EXAMPLES","modeLabel":"MODE BACA","title":"Menyeberang dengan Aman","mascotMessage":"Perhatikan lampunya ya!",
     "content":{"examples":[{"tone":"GOOD","label":"CONTOH BAIK","caption":"Lampu pejalan kaki hijau. ...","illustration":"CROSSING_GREEN"},
                            {"tone":"BAD","label":"CONTOH BURUK","caption":"Lampu pejalan kaki merah, ...","illustration":"CROSSING_RED_CAR"}]}},
    {"position":3,"kind":"QUIZ","modeLabel":"MODE KUIS","title":null,"mascotMessage":"Pilih jawabanmu!",
     "content":{"question":"Kamu ingin menyeberang jalan, tetapi lampu pejalan kaki berwarna merah. Apa yang harus kamu lakukan?",
                "options":[{"text":"Berlari cepat menyeberang","correct":false},
                           {"text":"Menunggu sampai lampu pejalan kaki hijau","correct":true},
                           {"text":"Menyeberang sambil bermain HP","correct":false},
                           {"text":"Mengikuti teman yang sudah menyeberang","correct":false}],
                "feedbackCorrect":"Benar! Tunggu lampu pejalan kaki hijau sebelum menyeberang.",
                "feedbackWrong":"Kurang tepat. Jawaban yang benar: tunggu sampai lampu pejalan kaki hijau."}}]}
  ```
- `POST /admin/courses/{id}/levels` `{"type":"LESSON","title":"...","position":2,"steps":[StepIn…]}`
  → **201** `AdminLevel`. A level is **created together with its steps** (never empty).
  `position` is optional (default: append at the end) and must be between 1 and `levelCount + 1`.
- `PATCH /admin/courses/{id}/levels/{position}` `{"title"?, "type"?}` → `AdminLevel`. Changing
  `type` fails with 422 (`field: "type"`) if the current steps don't fit the new type. Tell the
  editor to change the steps first.
- `PUT /admin/courses/{id}/levels/{position}/steps` `{"steps":[StepIn…]}` → `AdminLevel`.
  **Replaces all steps** of the level. Step order is the array order.
- `PUT /admin/courses/{id}/levels/order` `{"positions":[2,3,1,4]}` (every current position once,
  in the new order) → `AdminCourse`.
- `DELETE /admin/courses/{id}/levels/{position}` → `AdminCourse` (renumbered). Also deletes
  learners' completions of that level.

### `StepIn`: what you send for each step

```ts
type StepIn =
  | { kind: "READ";     title?: string | null; mascotMessage?: string | null;
      content: { paragraphs: string[] } }                        // 1–8 paragraphs
  | { kind: "EXAMPLES"; title?: string | null; mascotMessage?: string | null;
      content: { examples: { label: string;                      // e.g. "CONTOH BAIK", max 40 chars
                             tone: "GOOD" | "BAD";
                             caption: string;
                             illustration?: string | null }[] } } // 1–4 examples; key from /admin/meta
  | { kind: "QUIZ";     title?: string | null; mascotMessage?: string | null;
      content: { question: string;                               // max 300 chars
                 options: { text: string; correct: boolean }[];  // exactly 4, exactly 1 correct
                 feedbackCorrect: string; feedbackWrong: string } }
  | { kind: "SPOT";     title?: string | null; mascotMessage?: string | null;   // spot the difference
      content: { instruction: string;                            // max 200 chars
                 scene: string;                                  // key from /admin/meta scenes
                 differences: { spot: string;                    // a spot key of that scene, unique
                                label: string;                   // max 120 chars
                                explanation: string }[];         // 1–5 differences
                 maxMistakes?: number;                           // 0–5 wrong taps allowed, default 3
                 feedbackCorrect: string; feedbackWrong: string } };
```

Don't send `modeLabel` or `position`: the backend derives them. Limits: titles ≤ 120 chars,
`mascotMessage` ≤ 200, texts ≤ 1000, option text ≤ 200. Empty strings count as missing.

**Structure rules per level type:**
- `QUIZ` and `SPOT` are challenge steps.
- `LESSON`: 1–2 material steps (`READ` or `EXAMPLES`), then **exactly one challenge as the last step**.
- `PRACTICE`: **exactly 3 challenges**.

## Pages

1. **`/login`**: email + password. Shows the backend's error message.
2. **`/courses`**: the course table, ordered by number: number, title, unit label, level count,
   and a "Draf (belum tampil)" badge when `visibleToLearners` is false. Drag to reorder (save
   with `PUT /admin/courses/order`, optimistic update, roll back on error). Button "Kursus baru"
   opens a dialog (title, unit number, optional unit label).
3. **`/courses/[id]`**: edit the course fields inline. Below, the **level map**: a vertical path of
   level nodes styled like a learning path (LESSON = round node, PRACTICE = star/trophy node),
   each showing its position, title and step count. Drag to reorder. "Tambah level" offers "di
   akhir" or "sisipkan di sini" between nodes, and opens the level editor in create mode with that
   position. A delete button sits on each level.
4. **`/courses/[id]/levels/[position]`** (and `/courses/[id]/levels/new?position=n`), **the level
   editor**, the most important page:
   - Left side, the editor: type (LESSON/PRACTICE), title, then the step list. Each step is a card
     with a form specific to its kind:
     - READ: optional title, mascot message, a list of paragraph textareas (add/remove/reorder).
     - EXAMPLES: up to 4 example rows: label, tone (Baik/Buruk toggle), caption, and an
       illustration picker built from `/admin/meta` (show the description; "Tanpa gambar" = null).
     - QUIZ: question, exactly 4 option inputs, each with a radio "jawaban benar" (one radio group
       forces exactly one correct answer), feedback for correct and for wrong.
     - SPOT: instruction, a scene picker and a list of 1–5 differences (spot picker limited to that
       scene's spots, label, explanation), wrong taps allowed, feedback for success and failure.
   - Steps can be added (choose kind), removed and dragged to reorder. Show the structure rule for
     the current type from `meta.rules` and a live checklist (for example "✓ diakhiri 1 kuis").
     Disable Save while the client-side checks fail, but still show backend errors if they come.
     If the type is switched to PRACTICE, offer to replace the steps with 3 empty quiz templates.
   - Right side, the **phone preview**: renders the step being edited the way the Android app
     shows it. A mode chip ("MODE BACA" / "MODE KUIS" from `meta.modeLabels`), the title, the
     paragraphs, example cards with a green/red border by tone and a labelled placeholder box for
     the illustration (for example "🖼 CROSSING_GREEN"), quiz options as buttons that show the
     feedback when clicked, and the mascot speech bubble. Arrows to step through the steps.
   - Save: in create mode `POST .../levels`. In edit mode, `PATCH` the title/type if changed, then
     `PUT .../steps`. Show 422 errors on the exact input via `field` (e.g. `steps.2.content.options`
     → the options block of the 3rd step card; scroll to it and highlight it).
   - Warn before leaving with unsaved changes.

## Confirmations and safety

- Deleting a course or level must use a confirm dialog that says **progress will be lost**
  (text from `meta.rules.delete`). For a course, the user must type its title to confirm.
- After a reorder, insert or delete, show a short notice: "Nomor level di aplikasi ikut berubah."
- Show a persistent hint after content edits: "Setelah mengubah teks materi, minta tim backend
  menjalankan ulang ingest agar chatbot memakai teks terbaru." (Chat re-indexing is a manual
  backend script for now.)

## Look and feel

Clean and friendly, matching a children's learning app: rounded cards, soft green as the primary
colour, readable 16px+ text. Desktop-first (editors work on laptops), usable on tablets.
Accessible: labels on every input, visible keyboard focus, sufficient contrast.

## Out of scope

User management (admins are promoted by the backend team with a script), analytics, image
uploads (illustrations are drawn by the app, so you pick a key, you don't upload a file), chat
corpus management, new step kinds (adding one needs app and backend work first).

## Done when

- An admin can log in. A learner account is refused.
- Create a course → it shows as a draft → add a LESSON level with READ + QUIZ steps → it becomes
  visible. Check in the API: `GET /courses` with a learner token now includes it.
- Insert a level at position 1 and see the others shift. Reorder by drag. Delete one.
- Every backend validation error (try a quiz with 2 correct answers) appears on the right input.
- Editing a seeded level and saving it without changes succeeds.
- No token is ever readable from browser JavaScript.
