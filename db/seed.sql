-- Legaloo seed data, part 2 of the setup. Order on a new or migrated database:
--
--   uv run alembic upgrade head
--   uv run python scripts/seed_materi.py      # the 19 chapters (SD 101-105, SMP 201-206, SMA 301-308)
--   psql "$DATABASE_URL" -f db/seed.sql       # this file
--
-- Part 1 (Judge cases) is safe to re-run. Part 2 (demo users) DELETES and recreates the demo
-- accounts with progress dated relative to "today" in Asia/Jakarta. Re-run it on the morning of
-- a demo so the streak and the daily bar look right. Neither part touches the curriculum.

begin;

-- ======================================================== Part 1: Judge cases
-- "Jadi Hakim" cases unlock when every unit of their chapter is completed (exam passed).
-- DRAFTS (2026-12-02): have someone check the legal content before a public release.
-- These are the 12 drafts written for the old courses 1-4, moved to the matching new
-- chapters: SD bab 1-4 and SMP bab 3. Chapters without cases keep judgeUnlocked = false.
-- Existing rows are moved first, so their ids (and learners' best results) stay stable.
update judge_cases j set course_id = m.new_c, position = m.new_p
from (values
  (1, 1, 101, 3),
  (1, 2, 102, 1),
  (1, 3, 102, 2),
  (2, 1, 101, 1),
  (2, 2, 104, 1),
  (2, 3, 101, 2),
  (3, 1, 102, 3),
  (3, 2, 203, 1),
  (3, 3, 102, 4),
  (4, 1, 103, 1),
  (4, 2, 103, 2),
  (4, 3, 103, 3)
) as m(old_c, old_p, new_c, new_p)
where j.course_id = m.old_c and j.position = m.old_p
  and not exists (select 1 from judge_cases x where x.course_id = m.new_c and x.position = m.new_p);

delete from judge_cases where (course_id, position) not in (values (101, 1), (101, 2), (101, 3), (102, 1), (102, 2), (102, 3), (102, 4), (103, 1), (103, 2), (103, 3), (104, 1), (203, 1));

insert into judge_cases (course_id, position, title, scenario, options, explanation, key_points) values
  (101, 1, 'Meja Penuh Coretan', 'Raka mencoret-coret meja kelas dengan spidol permanen karena bosan. Saat ditegur temannya, Raka berkata, "Kan bukan mejaku sendiri."', '[{"text": "Tidak apa-apa karena meja itu milik sekolah, bukan milik Raka", "correct": false}, {"text": "Raka melanggar tata tertib dan sebaiknya membersihkan meja itu", "correct": true}, {"text": "Raka harus membelikan meja baru untuk seluruh kelas", "correct": false}, {"text": "Gurunya yang salah karena tidak menjaga meja", "correct": false}]'::jsonb, 'Meja sekolah dipakai bersama, jadi semua siswa wajib menjaganya. Merusak fasilitas sekolah melanggar tata tertib. Sanksi yang adil membuat Raka memperbaiki kesalahannya, misalnya membersihkan meja.', '["Meja sekolah adalah fasilitas milik bersama yang wajib dijaga", "Merusak fasilitas sekolah melanggar tata tertib dan merugikan semua siswa", "Sanksi yang adil adalah memperbaiki kesalahan, misalnya membersihkan meja"]'::jsonb),
  (101, 2, 'Terlambat Karena Menolong', 'Bima terlambat 10 menit karena menolong seorang nenek yang terjatuh di jalan. Guru piket langsung ingin menghukum Bima berdiri di lapangan tanpa mendengar alasannya.', '[{"text": "Bima harus langsung dihukum tanpa ditanya, karena aturan tetap aturan", "correct": false}, {"text": "Guru sebaiknya mendengar alasan Bima dulu sebelum memutuskan sanksi", "correct": true}, {"text": "Mulai sekarang Bima boleh terlambat kapan saja", "correct": false}, {"text": "Bima sebaiknya berbohong supaya tidak dihukum", "correct": false}]'::jsonb, 'Datang tepat waktu memang tata tertib sekolah. Namun, keputusan yang adil selalu mendengar kedua pihak dulu. Bima sebaiknya jujur menjelaskan alasannya, dan guru mempertimbangkannya sebelum memberi sanksi.', '["Datang tepat waktu memang termasuk tata tertib sekolah", "Sebelum memberi sanksi, alasan siswa perlu didengar dulu supaya adil", "Bima sebaiknya jujur menjelaskan alasannya"]'::jsonb),
  (101, 3, 'Musik Keras Malam Hari', 'Pukul 10 malam, Dodi (12 tahun) memutar musik sangat keras di rumahnya. Tetangganya, Bu Ani, sedang menidurkan bayinya yang sakit dan meminta Dodi mengecilkan suara. Dodi menjawab, "Ini rumahku, aku berhak!"', '[{"text": "Dodi benar, di rumahnya sendiri ia bebas melakukan apa saja", "correct": false}, {"text": "Dodi boleh mendengarkan musik, tetapi harus mengecilkan suaranya agar tidak mengganggu tetangga", "correct": true}, {"text": "Dodi harus dilarang mendengarkan musik selamanya", "correct": false}, {"text": "Bu Ani yang harus pindah rumah", "correct": false}]'::jsonb, 'Setiap orang punya hak, tetapi hak kita dibatasi oleh hak orang lain. Dodi boleh mendengarkan musik asal tidak mengganggu tetangga yang perlu beristirahat.', '["Dodi memang punya hak untuk mendengarkan musik", "Hak Dodi dibatasi oleh hak orang lain, yaitu hak tetangga untuk beristirahat", "Hak dan kewajiban harus seimbang: Dodi wajib menghormati tetangganya"]'::jsonb),
  (102, 1, 'Tugas Kelompok', 'Kelompok Maya harus membuat poster untuk tugas sekolah. Rio, anggota kelompok, tidak pernah datang saat kerja kelompok. Namun, Rio ingin namanya tetap ditulis dan mendapat nilai yang sama.', '[{"text": "Rio berhak mendapat nilai yang sama karena ia anggota kelompok", "correct": false}, {"text": "Rio sebaiknya diajak ikut bekerja dulu, karena hak mendapat nilai datang bersama kewajiban ikut mengerjakan", "correct": true}, {"text": "Rio harus dikeluarkan dari sekolah", "correct": false}, {"text": "Maya harus mengerjakan semuanya sendiri dan diam saja", "correct": false}]'::jsonb, 'Hak selalu datang bersama kewajiban. Rio boleh berharap mendapat nilai, tetapi ia juga wajib ikut mengerjakan tugasnya. Masalah seperti ini bisa dibicarakan baik-baik atau disampaikan kepada guru.', '["Mendapat nilai adalah hak yang datang bersama kewajiban ikut mengerjakan tugas", "Tidak adil jika Rio menuntut hak tanpa menjalankan kewajibannya", "Masalahnya bisa dibicarakan baik-baik atau disampaikan kepada guru"]'::jsonb),
  (102, 2, 'Berjualan Sampai Malam', 'Sari berusia 11 tahun. Setiap hari pamannya menyuruh Sari berjualan di pinggir jalan dari pagi sampai malam, sehingga Sari tidak bisa pergi ke sekolah.', '[{"text": "Boleh, karena membantu keluarga adalah kewajiban anak", "correct": false}, {"text": "Tidak boleh. Sari berhak sekolah dan dilindungi, jadi ia perlu bercerita kepada orang dewasa yang dipercaya", "correct": true}, {"text": "Boleh, asal Sari diberi uang jajan", "correct": false}, {"text": "Boleh, asal Sari berhenti sekolah dengan izin pamannya", "correct": false}]'::jsonb, 'Sari masih anak, dan hak anak dilindungi Undang-Undang Perlindungan Anak. Anak berhak sekolah, bermain, dan beristirahat. Kalau ada anak yang dipaksa bekerja seperti ini, ia perlu bercerita kepada guru atau orang dewasa yang dipercaya, atau menghubungi SAPA 129.', '["Sari masih anak (belum 18 tahun), jadi haknya dilindungi UU Perlindungan Anak", "Sari berhak mendapat pendidikan serta waktu untuk bermain dan beristirahat", "Sari perlu bercerita kepada guru atau orang dewasa yang dipercaya"]'::jsonb),
  (102, 3, 'Belum Punya Akta Kelahiran', 'Tono berusia 7 tahun dan akan mendaftar ke SD. Orang tuanya belum membuat akta kelahiran untuk Tono karena merasa itu tidak penting.', '[{"text": "Tidak masalah, akta kelahiran tidak ada gunanya", "correct": false}, {"text": "Orang tua Tono sebaiknya segera mengurus akta kelahiran, karena identitas adalah hak Tono", "correct": true}, {"text": "Tono tidak perlu sekolah", "correct": false}, {"text": "Tono harus mengurus akta kelahirannya sendiri", "correct": false}]'::jsonb, 'Setiap anak berhak atas identitas diri, yaitu nama dan kewarganegaraan. Identitas itu dicatat dalam akta kelahiran, yang dibutuhkan untuk banyak hal seperti mendaftar sekolah. Mengurusnya adalah tanggung jawab orang tua.', '["Setiap anak berhak atas identitas diri (nama dan kewarganegaraan)", "Akta kelahiran mencatat identitas anak dan dibutuhkan, misalnya untuk mendaftar sekolah", "Mengurus akta kelahiran adalah tanggung jawab orang tua"]'::jsonb),
  (102, 4, 'Membantu di Rumah', 'Ayah dan Ibu Dini sama-sama bekerja. Dini (10 tahun) diminta merapikan kamarnya sendiri dan membantu mencuci piring setelah makan malam. Dini protes, "Anak tidak punya kewajiban apa-apa!"', '[{"text": "Dini benar, anak hanya punya hak", "correct": false}, {"text": "Membantu pekerjaan rumah yang ringan adalah cara menghormati dan membantu orang tua", "correct": true}, {"text": "Dini harus mengerjakan semua pekerjaan rumah sendirian", "correct": false}, {"text": "Orang tua Dini melanggar hukum", "correct": false}]'::jsonb, 'Dalam keluarga, setiap anggota punya peran. Anak berhak diasuh dan dilindungi, dan anak juga punya kewajiban menghormati serta membantu orang tua. Tugas ringan yang sesuai usia tidak melanggar hak anak.', '["Anak juga punya kewajiban, misalnya menghormati dan membantu orang tua", "Tugasnya ringan dan sesuai usia, jadi tidak melanggar hak anak", "Hak dan kewajiban dalam keluarga harus seimbang"]'::jsonb),
  (103, 1, 'Dekat Kok, Tidak Usah Helm', 'Ayah Andi mengantar Andi ke sekolah naik sepeda motor. Jaraknya hanya 500 meter, jadi Ayah bilang Andi tidak perlu memakai helm.', '[{"text": "Benar, helm hanya wajib untuk perjalanan jauh", "correct": false}, {"text": "Salah. Pengemudi dan penumpang motor wajib memakai helm SNI walaupun jaraknya dekat", "correct": true}, {"text": "Hanya Ayah yang wajib memakai helm", "correct": false}, {"text": "Boleh tanpa helm asal motornya pelan", "correct": false}]'::jsonb, 'Menurut UU No. 22 Tahun 2009, pengemudi dan penumpang sepeda motor wajib memakai helm SNI. Kewajiban ini tetap berlaku walaupun jaraknya dekat, karena kecelakaan bisa terjadi di mana saja.', '["Pengemudi dan penumpang sepeda motor wajib memakai helm SNI", "Kewajiban memakai helm tetap berlaku walaupun jaraknya dekat", "Helm melindungi kepala jika terjadi kecelakaan"]'::jsonb),
  (103, 2, 'Naik Motor ke Sekolah', 'Gilang kelas 8 SMP ingin mengendarai motor sendiri ke sekolah karena beberapa temannya juga begitu. Orang tuanya mengizinkan.', '[{"text": "Boleh, karena orang tuanya sudah mengizinkan", "correct": false}, {"text": "Tidak boleh, karena Gilang belum cukup umur untuk membuat SIM C", "correct": true}, {"text": "Boleh, asal tidak lewat jalan raya besar", "correct": false}, {"text": "Boleh, asal teman-temannya juga ikut", "correct": false}]'::jsonb, 'Untuk mengendarai motor di jalan, seseorang wajib punya SIM. SIM C baru bisa dibuat pada usia 17 tahun. Izin orang tua tidak bisa menggantikan SIM.', '["Mengendarai kendaraan bermotor di jalan wajib punya SIM", "SIM C baru bisa dibuat pada usia 17 tahun, jadi anak SMP belum boleh", "Izin orang tua tidak menggantikan SIM"]'::jsonb),
  (103, 3, 'Lampu Merah, Jalan Sepi', 'Sinta terburu-buru pergi les. Lampu pejalan kaki masih merah, tetapi jalanan terlihat sepi. Sinta ingin langsung menyeberang.', '[{"text": "Boleh, karena jalanan sepi", "correct": false}, {"text": "Sinta sebaiknya menunggu lampu pejalan kaki hijau, lalu menyeberang di zebra cross", "correct": true}, {"text": "Boleh, asal berlari secepat mungkin", "correct": false}, {"text": "Boleh, asal sambil melihat HP untuk cek waktu", "correct": false}]'::jsonb, 'Lampu merah untuk pejalan kaki artinya berhenti dan menunggu. Kendaraan bisa datang tiba-tiba, jadi terburu-buru bukan alasan. Menyeberanglah di zebra cross saat lampu pejalan kaki hijau.', '["Lampu merah untuk pejalan kaki artinya berhenti dan menunggu", "Menyeberang di zebra cross saat lampu pejalan kaki hijau", "Kendaraan bisa datang tiba-tiba, jadi terburu-buru bukan alasan"]'::jsonb),
  (104, 1, 'Ejekan di Grup Kelas', 'Setiap hari, beberapa siswa mengirim stiker ejekan tentang Lala di grup chat kelas. Lala jadi sedih dan tidak mau sekolah. Mereka bilang itu hanya bercanda.', '[{"text": "Itu hanya bercanda, Lala saja yang terlalu sensitif", "correct": false}, {"text": "Itu perundungan dan harus dihentikan. Lala atau temannya sebaiknya melapor kepada guru", "correct": true}, {"text": "Lala sebaiknya membalas dengan mengejek mereka", "correct": false}, {"text": "Tidak masalah karena terjadinya di HP, bukan di sekolah", "correct": false}]'::jsonb, 'Mengejek seseorang berulang kali termasuk perundungan, walaupun disebut bercanda. Perundungan lewat chat juga menyakiti. Cara yang tepat adalah melapor kepada guru atau orang tua, bukan membalas.', '["Mengejek berulang kali termasuk perundungan, walaupun disebut bercanda", "Perundungan lewat chat tetap menyakiti dan tidak boleh dilakukan", "Yang tepat adalah melapor kepada guru atau orang tua, bukan membalas"]'::jsonb),
  (203, 1, 'Disuruh Menikah Saat SMP', 'Rina berusia 15 tahun dan masih SMP. Keluarganya ingin menikahkan Rina dan memintanya berhenti sekolah.', '[{"text": "Boleh, karena keluarganya sudah setuju", "correct": false}, {"text": "Tidak boleh. Batas usia menikah adalah 19 tahun, dan Rina berhak tetap sekolah", "correct": true}, {"text": "Boleh, asal Rina sudah lulus SD", "correct": false}, {"text": "Boleh, asal pernikahannya dirahasiakan", "correct": false}]'::jsonb, 'Menurut UU No. 16 Tahun 2019, laki-laki dan perempuan baru boleh menikah pada usia 19 tahun. Rina masih anak dan berhak terus sekolah. Orang tua justru wajib mencegah anak menikah terlalu muda.', '["Menurut UU No. 16 Tahun 2019, usia minimal menikah adalah 19 tahun", "Rina masih anak dan berhak tetap sekolah", "Orang tua wajib mencegah anak menikah terlalu muda"]'::jsonb)
  on conflict (course_id, position) do update set title = excluded.title, scenario = excluded.scenario,
    options = excluded.options, explanation = excluded.explanation, key_points = excluded.key_points;

-- ======================================================== Part 2: demo users
-- Passwords: budi@legaloo.id / legaloo123 (SD), siti.rahma@gmail.com / hukum2026 (SMP),
-- bcrypt cost 12. Delete + insert (not update): the jenjang trigger refuses changing it.
delete from users where lower(email) in ('budi@legaloo.id', 'siti.rahma@gmail.com')
   or lower(email) like '%@demo.legaloo.id';

insert into users (id, name, email, password_hash, daily_goal_minutes, education_level, education_level_set_at) values
  ('11111111-1111-4111-8111-111111111111', 'Budi Santoso',   'budi@legaloo.id',      '$2b$12$qOSwwJsxUngmDP9iip4Q/.8JOOqh/asT7fsDW.z5z/I37pB5/KL6u', 10, 'SD',  now()),
  ('22222222-2222-4222-8222-222222222222', 'Siti Rahmawati', 'siti.rahma@gmail.com', '$2b$12$rgBXwNyhqY7FscsNe3v3Z.WbXwMPUrR9AlMoCqb9MqLfS7FIEaY36', 10, 'SMP', now());

-- Budi (SD): bab 1 and bab 2 finished, bab 3 units 1-2 done, so bab 3 unit 3 (the quiz with
-- the DRAG game) is ACTIVE and bab 3 is his current course. Only the quiz unit, the
-- practice level (SD bab 1 only, position 5, before the exam at 6) and the exam give stars:
--   bab 1: quiz 2, practice 1, exam 90 on the first attempt -> 3
--   bab 2: quiz 2, exam 60 (failed) then 80 (passed) -> recorded score 60, stars 2
-- = 10 stars. His wallet is created on first use and pays these out: 100 coins, exactly
-- the cheapest border (solid_blue) in the demo. Rina A. has 12 (reached earlier), so Budi passes her on the leaderboard by
-- playing bab 3 unit 3 with 3/3 in the demo. Judge Mode is open for bab 1 and bab 2.
insert into level_completions (user_id, course_id, level_position, correct, completed_at, stars, stars_updated_at)
select '11111111-1111-4111-8111-111111111111', c, p, true, now() - d * interval '1 day', s,
       now() - d * interval '1 day'
from (values (101, 1, 0, 14), (101, 2, 0, 13), (101, 3, 2, 13), (101, 4, 0, 12), (101, 5, 1, 12), (101, 6, 3, 11),
             (102, 1, 0, 9), (102, 2, 0, 8), (102, 3, 2, 7), (102, 4, 0, 6), (102, 5, 2, 4),
             (103, 1, 0, 2), (103, 2, 0, 1)) as v(c, p, s, d);

insert into exam_attempts (user_id, course_id, level_position, attempt_number, score, correct_count, total, answers, passed, minutes_spent, created_at)
select '11111111-1111-4111-8111-111111111111', c,
       (select position from levels where course_id = c and unit_kind = 'EXAM'), a, score, score / 10, 10,
       '[0, 0, 0, 0, 0, 0, 0, 0, 0, 0]'::jsonb, score >= 70, 6, now() - d * interval '1 day'
from (values (101, 1, 90, 11), (102, 1, 60, 5), (102, 2, 80, 4)) as v(c, a, score, d);

-- Budi: goal met on each of the previous 7 days, 6 of 10 minutes today -> streak 7, bar 6/10.
insert into study_log (user_id, study_date, minutes)
select '11111111-1111-4111-8111-111111111111',
       (now() at time zone 'Asia/Jakarta')::date - d,
       case when d = 0 then 6 else 12 end
from generate_series(0, 7) as d;

-- Siti (SMP) is a fresh account: no completions, so only SMP bab 1 unit 1 is open.

-- Fictional SD learners for the leaderboard. They can't log in (the password hash is not
-- bcrypt). Each completes SD units in order (bab, unit) until `total` stars are reached:
-- the quiz, practice and exam units give 3 stars each (the last one the remainder), the others 0. Their newest
-- star is `d` days ago (the leaderboard tie-break).
insert into users (id, name, email, password_hash, daily_goal_minutes, education_level)
select id, name, email, '!', 10, 'SD'
from (values
  ('33333333-0000-4000-8000-000000000001'::uuid, 'Dimas Pratama',  'dimas@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000002'::uuid, 'Ayu Lestari',    'ayu@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000003'::uuid, 'Fajar Nugroho',  'fajar@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000004'::uuid, 'Putri Maharani', 'putri@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000005'::uuid, 'Rina Amelia',    'rina@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000006'::uuid, 'Bagus Setiawan', 'bagus@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000007'::uuid, 'Nadia Kusuma',   'nadia@demo.legaloo.id'),
  ('33333333-0000-4000-8000-000000000008'::uuid, 'Rizky Hidayat',  'rizky@demo.legaloo.id')
) as v(id, name, email);

with learner(id, total, d) as (values
  ('33333333-0000-4000-8000-000000000001'::uuid, 27, 2),
  ('33333333-0000-4000-8000-000000000002'::uuid, 24, 4),
  ('33333333-0000-4000-8000-000000000003'::uuid, 21, 2),
  ('33333333-0000-4000-8000-000000000004'::uuid, 18, 6),
  ('33333333-0000-4000-8000-000000000005'::uuid, 12, 3),
  ('33333333-0000-4000-8000-000000000006'::uuid,  9, 5),
  ('33333333-0000-4000-8000-000000000007'::uuid,  6, 1),
  ('33333333-0000-4000-8000-000000000008'::uuid,  3, 2)
),
lv as (
  select l.course_id, l.position, l.unit_kind in ('QUIZ', 'PRACTICE', 'EXAM') as gives,
         row_number() over w as n,
         count(*) filter (where l.unit_kind in ('QUIZ', 'PRACTICE', 'EXAM')) over w as k
  from levels l join courses c on c.id = l.course_id
  where c.education_level = 'SD' and c.is_active
  window w as (order by c.number, l.position)
)
insert into level_completions (user_id, course_id, level_position, correct, completed_at, stars, stars_updated_at)
select learner.id, lv.course_id, lv.position, true,
       now() - learner.d * interval '1 day' - (100 - lv.n) * interval '1 hour',
       case when lv.gives then least(3, learner.total - 3 * (lv.k - 1)) else 0 end,
       now() - learner.d * interval '1 day' - (100 - lv.n) * interval '1 hour'
from learner join lv
  on (lv.gives and lv.k <= ceil(learner.total / 3.0))
  or (not lv.gives and lv.k < ceil(learner.total / 3.0));

commit;
