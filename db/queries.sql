-- Reference queries (tested against the Alembic schema + seed). course_repository runs the
-- courses query with text(); there the binds are cast(:user_id as uuid), cast(:level as text)
-- and cast(:course_id as int). psql style here: :'uid', :'level' (SD|SMP|SMA), :course_id
-- (null for every course).
-- Rules (2026-12-02): a learner sees only the active courses (chapters) of their jenjang that
-- have levels. Levels unlock in order inside a chapter; chapter n opens once every earlier
-- chapter of the jenjang is fully completed or has its exam passed (2026-12-04: so a PRACTICE
-- level inserted before an exam someone already passed doesn't close the next chapters).
-- Current course = course of the most recent completion that still has unfinished levels,
-- else the lowest-numbered course with unfinished levels, else the first chapter.
-- Stars: only QUIZ, PRACTICE and EXAM units (and old levels without a unit kind) can give stars.
-- exam_score = the first exam attempt's score (the recorded score, never overwritten).

-- courses for user
with vis as (
  select c.* from courses c
  where c.is_active and c.education_level = :'level'
    and exists (select 1 from levels l where l.course_id = c.id)
),
done as (
  select course_id, level_position, completed_at, stars from level_completions
  where user_id = :'uid' and course_id in (select id from vis)
),
counts as (
  select v.id, v.number,
    (select count(*) from levels l where l.course_id = v.id) as n,
    (select count(*) from done d where d.course_id = v.id) as n_done,
    exists (select 1 from done d join levels l on l.course_id = d.course_id
              and l.position = d.level_position
            where d.course_id = v.id and l.unit_kind = 'EXAM') as exam_passed
  from vis v
),
opened as (
  select c.id, not exists (
    select 1 from counts p where p.number < c.number
      and p.n_done < p.n and not p.exam_passed) as is_open
  from counts c
),
exam as (
  select course_id, level_position, score from exam_attempts
  where user_id = :'uid' and attempt_number = 1
),
judge as (
  select j.course_id, count(*) as n, coalesce(sum(a.best_stars), 0) as s
  from judge_cases j
  left join judge_attempts a on a.case_id = j.id and a.user_id = :'uid'
  group by j.course_id
),
cur as (
  select coalesce(
    (select d.course_id from done d join counts t on t.id = d.course_id
       where t.n_done < t.n order by d.completed_at desc limit 1),
    (select id from counts where n_done < n order by number limit 1),
    (select id from vis order by number limit 1)) as course_id
)
select c.id, c.number, c.title, c.unit_number, c.unit_label, c.education_level,
  c.objectives, c.legal_basis,
  round((count(d.level_position)::numeric / count(l.position)),2) as progress,
  c.id = (select course_id from cur) as is_current,
  coalesce(sum(d.stars), 0) as stars,
  count(*) filter (where l.unit_kind is null
                   or l.unit_kind in ('QUIZ', 'PRACTICE', 'EXAM')) as star_levels,
  coalesce((select n from judge where judge.course_id = c.id), 0) as judge_case_count,
  coalesce((select s from judge where judge.course_id = c.id), 0) as judge_stars,
  json_agg(json_build_object('id', l.position, 'type', l.type, 'title', l.title,
     'unit_kind', l.unit_kind, 'exam_score', e.score,
     'stars', coalesce(d.stars, 0), 'state',
     case when d.level_position is not null then 'COMPLETED'
          when o.is_open and l.position = (select min(l2.position) from levels l2 where l2.course_id=c.id
               and not exists (select 1 from done d3 where d3.course_id=l2.course_id and d3.level_position=l2.position)) then 'ACTIVE'
          else 'LOCKED' end) order by l.position) as levels
from vis c
join levels l on l.course_id = c.id
join opened o on o.id = c.id
left join done d on d.course_id = l.course_id and d.level_position = l.position
left join exam e on e.course_id = l.course_id and e.level_position = l.position
  and l.unit_kind = 'EXAM'
where (:course_id is null or c.id = :course_id)
group by c.id, c.number, c.title, c.unit_number, c.unit_label, c.education_level,
  c.objectives, c.legal_basis, o.is_open
order by c.number;

-- exam summary for one level: recorded score = attempt 1, passed = any attempt passed
-- select (array_agg(score order by attempt_number))[1] as recorded_score, count(*) as attempts,
--        coalesce(bool_or(passed), false) as passed
-- from exam_attempts where user_id = :'uid' and course_id = :course_id and level_position = 5;

-- streak
with today as (select (now() at time zone 'Asia/Jakarta')::date d),
goal as (select daily_goal_minutes g from users where id = :'uid'),
met as (select study_date from study_log, goal where user_id = :'uid' and minutes >= g),
start as (select case when exists (select 1 from met, today where study_date = today.d) then (select d from today) else (select d from today) - 1 end s)
select count(*) as streak from (
  select study_date, (select s from start) - study_date as off,
         row_number() over (order by study_date desc) - 1 as rn
  from met where study_date <= (select s from start)
) x where off = rn;

-- course state additions (2026-12-02), as run by course_repository: best stars per level
-- come from level_completions.stars; per-course Judge totals:
--   select j.course_id, count(*) n, coalesce(sum(a.best_stars), 0) s
--   from judge_cases j left join judge_attempts a on a.case_id = j.id and a.user_id = :'uid'
--   group by j.course_id;

-- leaderboard: level stars + Judge stars; ties go to whoever reached the total first
-- (stars_updated_at only moves when stars go up). Admins are left out.
with s as (
  select user_id, stars, stars_updated_at from level_completions where stars > 0
  union all
  select user_id, best_stars, stars_updated_at from judge_attempts where best_stars > 0
),
t as (select user_id, sum(stars)::int total, max(stars_updated_at) reached from s group by user_id),
r as (
  select u.id, u.name, t.total,
         row_number() over (order by t.total desc, t.reached asc nulls last, u.id) rnk
  from t join users u on u.id = t.user_id where u.role = 'LEARNER'
)
select id, name, total, rnk from r where rnk <= 20 or id = :'uid' order by rnk;

-- spend one Token Hakim atomically; no row returned = none left. :max = 2 + least(streak, 5)
insert into ai_token_usage (user_id, usage_date, used)
values (:'uid', (now() at time zone 'Asia/Jakarta')::date, 1)
on conflict (user_id, usage_date) do update set used = ai_token_usage.used + 1
  where ai_token_usage.used < :max
returning usage_date;
