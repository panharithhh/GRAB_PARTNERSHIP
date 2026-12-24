-- Event Partner: the full schema. Run once on a NEW Supabase project.
-- After it has been run, never edit it. Later changes go in 002_..., 003_...
begin;

-- New tables and functions stay closed to the browser, also in later migrations
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges revoke execute on functions from public;
alter default privileges in schema public revoke execute on functions from public, anon, authenticated;

-- 1. PEOPLE ------------------------------------------------------------
create table public.staff (
  user_id uuid primary key references auth.users(id),
  email text not null unique check (email = lower(email)),
  display_name text not null,
  role text not null default 'reviewer' check (role in ('reviewer','admin')),
  joined_at timestamptz,            -- empty = invited, not signed in yet
  disabled_at timestamptz,          -- never delete staff, old decisions need the name
  updated_by uuid references public.staff(user_id),
  created_at timestamptz not null default now()
);

-- no account and no password. Telegram tells us who they are
create table public.organizers (
  id uuid primary key default gen_random_uuid(),
  tg_chat_id bigint not null unique,
  contact_name text,
  org_name text,
  phone text,
  created_at timestamptz not null default now()
);

-- one chat for each organizer: where the bot is, and how staff see the chat
create table public.conversations (
  organizer_id uuid primary key references public.organizers(id),
  step text not null default 'menu',
  data jsonb not null default '{}', -- small notes for the current step only
  paused boolean not null default false,
  quiet_until timestamptz,          -- after a staff reply, messages go straight to staff
  busy_told_at timestamptz,         -- "our team is busy" is sent once
  archived_at timestamptz,
  updated_at timestamptz not null default now()
);

-- 2. RULES AND SETTINGS ------------------------------------------------
-- each change adds a version, so old requests keep their score
create table public.rules_versions (
  version int generated always as identity primary key,
  audience_fit smallint not null default 30 check (audience_fit >= 0),
  mobility_demand smallint not null default 25 check (mobility_demand >= 0),
  measurable_value smallint not null default 20 check (measurable_value >= 0),
  brand_visibility smallint not null default 25 check (brand_visibility >= 0),
  min_weeks smallint not null default 4 check (min_weeks >= 0),
  min_people int not null default 500 check (min_people >= 0),
  cities text[] not null default '{Phnom Penh,Siem Reap,Battambang,Sihanoukville}',
  low_score_below smallint not null default 60 check (low_score_below between 0 and 100),
  created_by uuid references public.staff(user_id),
  created_at timestamptz not null default now(),
  check (audience_fit + mobility_demand + measurable_value + brand_visibility = 100)
);

create table public.settings (
  id smallint primary key default 1 check (id = 1),
  monthly_budget numeric(12,2) not null default 25000 check (monthly_budget >= 0),
  max_proposals_per_day smallint not null default 3 check (max_proposals_per_day > 0),
  max_wrong_files_per_day smallint not null default 3 check (max_wrong_files_per_day > 0),
  offer_days smallint not null default 7 check (offer_days > 0),
  quiet_hours smallint not null default 24 check (quiet_hours >= 0),
  contact_days smallint not null default 3 check (contact_days > 0),
  group_alerts boolean not null default true,
  updated_by uuid references public.staff(user_id),
  updated_at timestamptz not null default now()
);

-- who changed a setting, a bot answer or a staff account. Filled by triggers
create table public.admin_log (
  id bigint generated always as identity primary key,
  what text not null,
  staff_id uuid references public.staff(user_id),
  before jsonb,
  after jsonb not null,
  created_at timestamptz not null default now()
);

-- 3. FILES AND DRAFTS --------------------------------------------------
-- the daily limits are counted from this table
create table public.proposal_files (
  id uuid primary key default gen_random_uuid(),
  organizer_id uuid not null references public.organizers(id),
  r2_key text not null unique,
  file_name text not null,
  bytes int not null check (bytes between 1 and 20971520),
  sha256 text not null,             -- finds the same file sent again
  state text not null default 'waiting' check (state in ('waiting','reading','proposal','not_proposal','failed')),
  ai_result jsonb,                  -- everything AI found. The PDF is read only once
  created_at timestamptz not null default now(),
  check (state <> 'proposal' or ai_result is not null)
);
create index on public.proposal_files (organizer_id, created_at);
create index on public.proposal_files (organizer_id, sha256);

create table public.drafts (
  id uuid primary key default gen_random_uuid(),
  organizer_id uuid not null references public.organizers(id),
  file_id uuid not null unique references public.proposal_files(id),
  fields jsonb not null default '{}',
  missing text[] not null default '{}',
  status text not null default 'open' check (status in ('open','confirmed','dropped')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index one_open_draft on public.drafts (organizer_id) where status = 'open';

-- 4. REQUESTS ----------------------------------------------------------
create sequence public.request_code start 1001;

create table public.requests (
  id uuid primary key default gen_random_uuid(),
  code text not null unique default 'R' || nextval('public.request_code'),
  organizer_id uuid not null references public.organizers(id),
  file_id uuid not null unique references public.proposal_files(id),
  -- what the organizer confirmed. A trigger stops any later change
  contact_name text not null, org_name text not null, phone text not null,
  name text not null, event_type text not null, city text not null,
  event_date date not null, venue text not null,
  people int not null check (people > 0),
  support_amount numeric(12,2) not null check (support_amount >= 0), -- 0 = no money. With packages: the lowest price
  support_note text not null default '',
  -- where it is now
  status text not null default 'submitted' check (status in
    ('submitted','info','offered','in_discussion','expired','approved','declined','closed')),
  status_at timestamptz not null default now(),
  staff_reminded_at timestamptz,
  -- score and advice, for staff only
  score smallint check (score between 0 and 100),
  score_parts jsonb,                -- points for each part
  rule_checks jsonb,                -- must-pass rules as they were on that day
  rules_version int references public.rules_versions(version),
  advice jsonb,                     -- Jev's answers, the suggestion and the reasons. See docs/ARCHITECTURE.md
  -- the result
  agreed_amount numeric(12,2) check (agreed_amount >= 0),
  agreed_includes text,
  approved_at timestamptz,          -- the budget month comes from this
  end_reason text,
  submitted_at timestamptz not null default now(),
  check (support_amount > 0 or support_note <> ''),
  check (status <> 'approved' or (agreed_amount is not null and approved_at is not null)),
  check ((score is null) = (rules_version is null)),
  check (coalesce(advice->>'suggestion','approve') in ('approve','counter','info','decline'))
);
create index on public.requests (status, score desc);
create index on public.requests (organizer_id);
create index on public.requests (approved_at) where status = 'approved';

create table public.request_packages (
  id bigint generated always as identity primary key,
  request_id uuid not null references public.requests(id),
  position smallint not null,
  name text not null,
  amount numeric(12,2) not null check (amount >= 0),
  includes text not null default '',
  unique (request_id, position)
);

create table public.offers (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references public.requests(id),
  amount numeric(12,2) not null check (amount >= 0),
  includes text not null default '',
  status text not null default 'open' check (status in ('open','accepted','countered','declined','ended')),
  sent_by uuid not null references public.staff(user_id),
  created_at timestamptz not null default now(),
  delivered_at timestamptz,
  ends_at timestamptz not null,     -- 7 days from sending, then moved to 7 days from delivery
  reminded_at timestamptz,
  counter_amount numeric(12,2) check (counter_amount >= 0),
  counter_includes text,
  answered_at timestamptz,
  check (amount > 0 or includes <> ''),
  check ((status = 'countered') = (counter_amount is not null)),
  check ((counter_amount is null) = (counter_includes is null))
);
create unique index one_open_offer on public.offers (request_id) where status = 'open';
create index on public.offers (request_id, created_at);

-- everything that happened, in order. Rows are only added
create table public.request_events (
  id bigint generated always as identity primary key,
  request_id uuid not null references public.requests(id),
  kind text not null check (kind in ('submitted','approved','offer_sent','offer_sent_again','info_asked','staff_declined',
    'offer_accepted','offer_countered','offer_declined','info_answered','still_interested','offer_ended','closed')),
  actor text not null check (actor in ('organizer','staff','system')),
  staff_id uuid references public.staff(user_id),
  from_status text,
  to_status text not null,
  amount numeric(12,2),
  offer_id uuid references public.offers(id),
  package_id bigint references public.request_packages(id),
  note text,
  created_at timestamptz not null default now(),
  check ((actor = 'staff') = (staff_id is not null)),
  check (kind not in ('staff_declined','info_asked','closed') or coalesce(btrim(note),'') <> '')
);
create index on public.request_events (request_id, id);

-- 5. CHAT --------------------------------------------------------------
create table public.messages (
  id bigint generated always as identity primary key,
  organizer_id uuid not null references public.organizers(id),
  request_id uuid references public.requests(id),
  offer_id uuid references public.offers(id),
  sender text not null check (sender in ('organizer','staff','bot')),
  staff_id uuid references public.staff(user_id),
  kind text not null default 'message' check (kind in
    ('message','button','typed_offer','counter_offer','info_answer','still_interested','budget_problem')),
  body text not null,
  reply_to bigint references public.messages(id),
  needs_reply boolean not null default false,
  handled_at timestamptz,
  handled_by uuid references public.staff(user_id),
  tg_message_id bigint,             -- needed to quote a message or remove old buttons
  delivery text not null default 'sent' check (delivery in ('waiting','sent','failed')),
  created_at timestamptz not null default now(),
  check ((sender = 'staff') = (staff_id is not null)),
  check (not needs_reply or sender = 'organizer')
);
create index on public.messages (organizer_id, id);
create index on public.messages (request_id) where request_id is not null;
create index on public.messages (organizer_id) where needs_reply;

create table public.info_requests (
  id bigint generated always as identity primary key,
  request_id uuid not null references public.requests(id),
  question text not null check (btrim(question) <> ''),
  asked_by uuid not null references public.staff(user_id),
  asked_at timestamptz not null default now(),
  reminded_at timestamptz,
  answered_at timestamptz,
  answer_id bigint references public.messages(id),
  check ((answered_at is null) = (answer_id is null))
);
create index on public.info_requests (request_id);

create table public.bot_answers (
  id bigint generated always as identity primary key,
  question text not null,
  answer text not null,
  other_words text not null default '',
  show_as_button boolean not null default false,
  position smallint not null default 100,
  removed_at timestamptz,           -- hidden, not deleted
  updated_by uuid references public.staff(user_id),
  updated_at timestamptz not null default now()
);
create unique index on public.bot_answers (lower(question)) where removed_at is null;

create table public.bot_questions (
  id bigint generated always as identity primary key,
  organizer_id uuid not null references public.organizers(id),
  question text not null,
  result text not null check (result in ('answered','partly','unknown','own_request','offer','decision','private','other_grab','off_topic','about_bot')),
  answer_ids bigint[] not null default '{}', -- one question can use two answers
  sent_to_staff boolean not null default false,
  done_at timestamptz,              -- an admin wrote the answer
  created_at timestamptz not null default now()
);
create index on public.bot_questions (created_at) where result in ('unknown','partly') and done_at is null;

-- 6. MACHINES ----------------------------------------------------------
-- Telegram can send the same update twice. This stops the second one
create table public.telegram_updates (
  update_id bigint primary key,
  received_at timestamptz not null default now(),
  handled_at timestamptz,
  error text
);

create table public.processing_jobs (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('read_proposal','score_request','advice','send_message','tell_event','group_alert')),
  unique_key text not null unique,
  input jsonb not null default '{}',
  state text not null default 'waiting' check (state in ('waiting','running','done','failed')),
  tries smallint not null default 0,
  run_after timestamptz not null default now(),
  started_at timestamptz,           -- finds a job that stopped in the middle
  error text,
  created_at timestamptz not null default now()
);
create index on public.processing_jobs (run_after) where state in ('waiting','running');

-- cost and errors only. Never the PDF text
create table public.ai_runs (
  id bigint generated always as identity primary key,
  job_id bigint references public.processing_jobs(id) on delete set null,
  step text not null check (step in ('read_proposal','match_question','advice','draft_message')),
  model text not null,
  prompt_version text not null,
  ok boolean not null,
  ms int, tokens_in int, tokens_out int,
  error text,
  created_at timestamptz not null default now()
);

-- 7. GUARDS ------------------------------------------------------------
create function public.never_change() returns trigger language plpgsql set search_path = '' as $$
begin raise exception 'rows_are_only_added'; end $$;
create trigger t before update or delete on public.request_events for each row execute function public.never_change();
create trigger t before update or delete on public.request_packages for each row execute function public.never_change();
create trigger t before update or delete on public.rules_versions for each row execute function public.never_change();
create trigger t before update or delete on public.admin_log for each row execute function public.never_change();

-- only the moves in the final flow, and the confirmed details never change
create function public.guard_request() returns trigger language plpgsql set search_path = '' as $$
begin
  if (new.code, new.organizer_id, new.file_id, new.contact_name, new.org_name, new.phone, new.name, new.event_type, new.city, new.event_date, new.venue, new.people, new.support_amount, new.support_note, new.submitted_at)
    is distinct from (old.code, old.organizer_id, old.file_id, old.contact_name, old.org_name, old.phone, old.name, old.event_type, old.city, old.event_date, old.venue, old.people, old.support_amount, old.support_note, old.submitted_at) then
    raise exception 'request_is_confirmed'; end if;
  if new.status <> old.status then
    if not (case old.status
      when 'submitted' then new.status in ('approved','offered','info','declined','closed')
      when 'info' then new.status in ('submitted','offered','declined','closed')
      when 'offered' then new.status in ('approved','in_discussion','declined','expired','closed')
      when 'in_discussion' then new.status in ('approved','offered','declined','closed')
      when 'expired' then new.status in ('offered','in_discussion','declined','closed')
      else false end) then raise exception 'move_not_allowed'; end if;
    new.status_at := now(); new.staff_reminded_at := null;
  elsif old.status = 'approved' and (new.agreed_amount, new.approved_at) is distinct from (old.agreed_amount, old.approved_at) then
    raise exception 'approval_is_final';
  end if;
  return new;
end $$;
create trigger guard before update on public.requests for each row execute function public.guard_request();

create function public.log_admin_change() returns trigger language plpgsql set search_path = '' as $$
begin
  insert into public.admin_log(what, staff_id, before, after)
    values (tg_table_name, new.updated_by, case when tg_op = 'UPDATE' then to_jsonb(old) end, to_jsonb(new));
  return new;
end $$;
create trigger log after update on public.settings for each row when (new.updated_by is not null) execute function public.log_admin_change();
create trigger log after insert or update on public.bot_answers for each row when (new.updated_by is not null) execute function public.log_admin_change();
create trigger log after insert or update of role, disabled_at on public.staff for each row execute function public.log_admin_change();

-- a waiting message always gets a job, so it can't be forgotten
create function public.queue_message() returns trigger language plpgsql set search_path = '' as $$
begin
  insert into public.processing_jobs(kind, unique_key, input) values ('send_message', 'message:' || new.id, jsonb_build_object('message_id', new.id));
  return new;
end $$;
create trigger queue after insert on public.messages for each row when (new.delivery = 'waiting') execute function public.queue_message();

-- 8. MONEY -------------------------------------------------------------
-- budget - approved this month - held by open offers. Months follow Cambodia time
create function public.budget_left(skip_request uuid default null) returns numeric
language sql stable set search_path = '' as $$
  select (select monthly_budget from public.settings where id = 1)
    - coalesce((select sum(agreed_amount) from public.requests where status = 'approved'
        and approved_at >= date_trunc('month', now() at time zone 'Asia/Phnom_Penh') at time zone 'Asia/Phnom_Penh'), 0)
    - coalesce((select sum(amount) from public.offers where status = 'open' and request_id is distinct from skip_request), 0)
$$;
-- one decision at a time, so two people can never spend the same money
create function public.lock_budget() returns void
language sql set search_path = '' as $$ select pg_catalog.pg_advisory_xact_lock(4201) $$;

-- 9. STEPS OF THE FLOW -------------------------------------------------
-- internal: change the status, write the history and queue the message, all together or not at all
create function public.move_request(p_request uuid, p_to text, p_kind text, p_actor text, p_staff uuid default null,
  p_amount numeric default null, p_note text default null, p_offer uuid default null, p_package bigint default null) returns bigint
language plpgsql set search_path = '' as $$
declare was text; e bigint;
begin
  if p_actor = 'staff' and not exists (select 1 from public.staff where user_id = p_staff and disabled_at is null) then raise exception 'no_access'; end if;
  select status into was from public.requests where id = p_request;
  if was <> p_to then update public.requests set status = p_to where id = p_request; end if;
  -- a decision also answers what the organizer wrote about money
  if p_kind in ('approved','offer_sent','offer_sent_again','staff_declined') then
    update public.messages set needs_reply = false, handled_at = now(), handled_by = p_staff
      where request_id = p_request and needs_reply and kind in ('counter_offer','typed_offer','still_interested');
  end if;
  insert into public.request_events(request_id, kind, actor, staff_id, from_status, to_status, amount, offer_id, package_id, note)
    values (p_request, p_kind, p_actor, p_staff, case when p_kind <> 'submitted' then was end, p_to, p_amount, p_offer, p_package, p_note) returning id into e;
  insert into public.processing_jobs(kind, unique_key, input) values ('tell_event', 'event:' || e, jsonb_build_object('event_id', e));
  return e;
end $$;

create function public.confirm_draft(p_draft uuid, p_chat bigint) returns uuid
language plpgsql set search_path = '' as $$
declare d public.drafts; g public.organizers; f jsonb; r uuid; low numeric;
begin
  select x.* into d from public.drafts x join public.organizers o on o.id = x.organizer_id where x.id = p_draft and o.tg_chat_id = p_chat for update of x;
  if not found then raise exception 'not_found'; end if;
  if d.status <> 'open' then raise exception 'already_changed'; end if;
  if cardinality(d.missing) > 0 or exists (select 1 from jsonb_array_elements(coalesce(d.fields->'packages','[]')) x where x->>'amount' is null) then raise exception 'details_missing'; end if;
  select * into g from public.organizers where id = d.organizer_id;
  f := d.fields;
  if (f->>'event_date')::date <= (now() at time zone 'Asia/Phnom_Penh')::date then raise exception 'date_has_passed'; end if;
  select min((x->>'amount')::numeric) into low from jsonb_array_elements(coalesce(f->'packages','[]')) x;
  insert into public.requests(organizer_id, file_id, contact_name, org_name, phone, name, event_type, city, event_date, venue, people, support_amount, support_note)
    values (g.id, d.file_id, g.contact_name, g.org_name, g.phone, f->>'name', f->>'event_type', f->>'city', (f->>'event_date')::date, f->>'venue', (f->>'people')::int,
      coalesce(low, (f->>'support_amount')::numeric), coalesce(nullif(f->>'support_note',''), case when low is null then '' else 'Packages' end)) returning id into r;
  insert into public.request_packages(request_id, position, name, amount, includes)
    select r, n, x->>'name', (x->>'amount')::numeric, coalesce(x->>'includes','') from jsonb_array_elements(coalesce(f->'packages','[]')) with ordinality t(x, n);
  update public.drafts set status = 'confirmed', updated_at = now() where id = d.id;
  perform public.move_request(r, 'submitted', 'submitted', 'organizer');
  insert into public.processing_jobs(kind, unique_key, input) values ('score_request', 'score:' || r, jsonb_build_object('request_id', r));
  return r;
end $$;

-- Approve: the exact amount, or one package. The caller never sends an amount
create function public.approve_request(p_request uuid, p_staff uuid, p_package bigint default null) returns numeric
language plpgsql set search_path = '' as $$
declare r public.requests; p public.request_packages; has boolean; amt numeric; inc text;
begin
  perform public.lock_budget();
  select * into r from public.requests where id = p_request for update;
  if not found then raise exception 'not_found'; end if;
  if r.status <> 'submitted' then raise exception 'already_changed'; end if;
  has := exists (select 1 from public.request_packages where request_id = p_request);
  if has then
    select * into p from public.request_packages where id = p_package and request_id = p_request;
    if not found then raise exception 'choose_a_package'; end if;
    amt := p.amount; inc := concat_ws(': ', p.name, nullif(p.includes,''));
  else
    if p_package is not null then raise exception 'no_packages'; end if;
    amt := r.support_amount; inc := r.support_note;
  end if;
  if amt > public.budget_left(p_request) then raise exception 'over_budget'; end if;
  update public.requests set agreed_amount = amt, agreed_includes = inc, approved_at = now() where id = p_request;
  perform public.move_request(p_request, 'approved', 'approved', 'staff', p_staff, amt, inc, null, p.id);
  return amt;
end $$;

-- Approve the organizer's counter. The caller sends the offer they are looking at
create function public.approve_counter(p_request uuid, p_staff uuid, p_offer uuid) returns numeric
language plpgsql set search_path = '' as $$
declare r public.requests; o public.offers;
begin
  perform public.lock_budget();
  select * into r from public.requests where id = p_request for update;
  if not found then raise exception 'not_found'; end if;
  select * into o from public.offers where request_id = p_request order by created_at desc limit 1;
  if r.status <> 'in_discussion' or o.id is distinct from p_offer then raise exception 'already_changed'; end if;
  if o.status <> 'countered' then raise exception 'no_counter'; end if;
  if o.counter_amount > public.budget_left(p_request) then raise exception 'over_budget'; end if;
  update public.requests set agreed_amount = o.counter_amount, agreed_includes = o.counter_includes, approved_at = now() where id = p_request;
  perform public.move_request(p_request, 'approved', 'approved', 'staff', p_staff, o.counter_amount, o.counter_includes, o.id);
  return o.counter_amount;
end $$;

-- Counter offer, or the last offer again (p_keep)
create function public.send_offer(p_request uuid, p_staff uuid, p_amount numeric, p_includes text, p_keep boolean default false) returns uuid
language plpgsql set search_path = '' as $$
declare r public.requests; o uuid; last public.offers; inc text := btrim(coalesce(p_includes,''));
begin
  perform public.lock_budget();
  select * into r from public.requests where id = p_request for update;
  if not found then raise exception 'not_found'; end if;
  if r.status not in ('submitted','info','in_discussion','expired') then raise exception 'already_changed'; end if;
  select * into last from public.offers where request_id = p_request order by created_at desc limit 1;
  if p_keep then
    if last.id is null then raise exception 'no_last_offer'; end if;
    p_amount := last.amount; inc := last.includes;
  elsif r.status = 'submitted' and (case when exists (select 1 from public.request_packages where request_id = p_request)
      then exists (select 1 from public.request_packages where request_id = p_request and amount = p_amount)
      else p_amount = r.support_amount and lower(inc) = lower(r.support_note) end) then raise exception 'use_approve';
  elsif r.status = 'in_discussion' and last.status = 'countered' and p_amount = last.counter_amount and lower(inc) = lower(last.counter_includes) then raise exception 'use_approve';
  end if;
  if p_amount is null or p_amount < 0 or (p_amount = 0 and inc = '') then raise exception 'offer_not_complete'; end if;
  if p_amount > public.budget_left(p_request) then raise exception 'over_budget'; end if;
  insert into public.offers(request_id, amount, includes, sent_by, created_at, ends_at) values (p_request, p_amount, inc, p_staff, clock_timestamp(), public.offer_end()) returning id into o;
  perform public.move_request(p_request, 'offered', case when p_keep then 'offer_sent_again' else 'offer_sent' end, 'staff', p_staff, p_amount, inc, o);
  return o;
end $$;

-- the last moment to answer: 23:59 in Cambodia, after offer_days
create function public.offer_end() returns timestamptz
language sql stable set search_path = '' as $$
  select ((now() at time zone 'Asia/Phnom_Penh')::date + (select offer_days from public.settings where id = 1)::int + time '23:59') at time zone 'Asia/Phnom_Penh'
$$;

-- Telegram confirmed the offer, so the days start again from now
create function public.offer_delivered(p_offer uuid) returns timestamptz
language sql set search_path = '' as $$
  update public.offers set delivered_at = now(), ends_at = public.offer_end()
  where id = p_offer and status = 'open' and delivered_at is null returning ends_at
$$;

create function public.ask_info(p_request uuid, p_staff uuid, p_question text) returns bigint
language plpgsql set search_path = '' as $$
declare r public.requests; i bigint;
begin
  select * into r from public.requests where id = p_request for update;
  if not found then raise exception 'not_found'; end if;
  if r.status not in ('submitted','offered','in_discussion') then raise exception 'already_changed'; end if;
  insert into public.info_requests(request_id, question, asked_by) values (p_request, btrim(p_question), p_staff) returning id into i;
  -- an open offer stays open while we ask
  perform public.move_request(p_request, case when r.status = 'submitted' then 'info' else r.status end, 'info_asked', 'staff', p_staff, null, btrim(p_question));
  return i;
end $$;

create function public.decline_request(p_request uuid, p_staff uuid, p_reason text) returns void
language plpgsql set search_path = '' as $$
declare r public.requests;
begin
  select * into r from public.requests where id = p_request for update;
  if not found then raise exception 'not_found'; end if;
  if r.status not in ('submitted','info','in_discussion','expired') then raise exception 'already_changed'; end if;
  if coalesce(btrim(p_reason),'') = '' then raise exception 'reason_missing'; end if;
  update public.requests set end_reason = btrim(p_reason) where id = p_request;
  perform public.move_request(p_request, 'declined', 'staff_declined', 'staff', p_staff, null, btrim(p_reason));
end $$;

-- internal: the organizer's own open offer, locked
create function public.my_open_offer(p_offer uuid, p_chat bigint) returns public.offers
language plpgsql set search_path = '' as $$
declare o public.offers;
begin
  perform public.lock_budget();
  select f.* into o from public.offers f join public.requests r on r.id = f.request_id join public.organizers g on g.id = r.organizer_id
    where f.id = p_offer and g.tg_chat_id = p_chat for update of f, r;
  if not found then raise exception 'not_found'; end if;
  if o.status <> 'open' or o.ends_at < now() then raise exception 'offer_closed'; end if;
  return o;
end $$;

create function public.accept_offer(p_offer uuid, p_chat bigint) returns numeric
language plpgsql set search_path = '' as $$
declare o public.offers := public.my_open_offer(p_offer, p_chat);
begin
  if o.amount > public.budget_left(o.request_id) then raise exception 'over_budget'; end if;
  update public.offers set status = 'accepted', answered_at = now() where id = o.id;
  update public.requests set agreed_amount = o.amount, agreed_includes = o.includes, approved_at = now() where id = o.request_id;
  perform public.move_request(o.request_id, 'approved', 'offer_accepted', 'organizer', null, o.amount, o.includes, o.id);
  return o.amount;
end $$;

create function public.decline_offer(p_offer uuid, p_chat bigint) returns void
language plpgsql set search_path = '' as $$
declare o public.offers := public.my_open_offer(p_offer, p_chat);
begin
  update public.offers set status = 'declined', answered_at = now() where id = o.id;
  perform public.move_request(o.request_id, 'declined', 'offer_declined', 'organizer', null, null, null, o.id);
end $$;

-- the counter goes to the request and to the chat in one step
create function public.counter_offer(p_offer uuid, p_chat bigint, p_amount numeric, p_includes text) returns void
language plpgsql set search_path = '' as $$
declare o public.offers := public.my_open_offer(p_offer, p_chat); inc text := btrim(coalesce(p_includes,''));
begin
  if p_amount is null or p_amount < 0 or inc = '' then raise exception 'counter_not_complete'; end if;
  update public.offers set status = 'countered', counter_amount = p_amount, counter_includes = inc, answered_at = now() where id = o.id;
  insert into public.messages(organizer_id, request_id, offer_id, sender, kind, body, needs_reply)
    select organizer_id, id, o.id, 'organizer', 'counter_offer', case when p_amount = 0 then 'No money' else '$' || to_char(p_amount, 'FM999,999,990') end || ', ' || inc, true from public.requests where id = o.request_id;
  perform public.move_request(o.request_id, 'in_discussion', 'offer_countered', 'organizer', null, p_amount, inc, o.id);
end $$;

create function public.answer_info(p_info bigint, p_chat bigint, p_text text) returns void
language plpgsql set search_path = '' as $$
declare i public.info_requests; r public.requests; m bigint;
begin
  select x.* into i from public.info_requests x join public.requests q on q.id = x.request_id join public.organizers g on g.id = q.organizer_id
    where x.id = p_info and g.tg_chat_id = p_chat for update of x, q;
  if not found then raise exception 'not_found'; end if;
  select * into r from public.requests where id = i.request_id;
  if i.answered_at is not null or r.status in ('approved','declined','closed') then raise exception 'already_changed'; end if;
  insert into public.messages(organizer_id, request_id, sender, kind, body, needs_reply) values (r.organizer_id, r.id, 'organizer', 'info_answer', p_text, true) returning id into m;
  update public.info_requests set answered_at = now(), answer_id = m where id = i.id;
  perform public.move_request(r.id, case when r.status = 'info' and not exists (select 1 from public.info_requests where request_id = r.id and answered_at is null) then 'submitted' else r.status end,
    'info_answered', 'organizer', null, null, p_text);
end $$;

create function public.still_interested(p_request uuid, p_chat bigint) returns void
language plpgsql set search_path = '' as $$
declare r public.requests;
begin
  select q.* into r from public.requests q join public.organizers g on g.id = q.organizer_id where q.id = p_request and g.tg_chat_id = p_chat for update of q;
  if not found then raise exception 'not_found'; end if;
  if r.status <> 'expired' then raise exception 'already_changed'; end if;
  insert into public.messages(organizer_id, request_id, sender, kind, body, needs_reply) values (r.organizer_id, r.id, 'organizer', 'still_interested', 'I’m still interested', true);
  perform public.move_request(r.id, 'in_discussion', 'still_interested', 'organizer');
end $$;

-- the timer calls this. Offers end, unanswered questions close, past events close
create function public.close_due() returns int
language plpgsql set search_path = '' as $$
declare r public.requests; o uuid; n int := 0; why text;
begin
  perform public.lock_budget();
  for r in select * from public.requests where status in ('submitted','info','offered','in_discussion','expired') for update loop
    why := case when r.event_date < (now() at time zone 'Asia/Phnom_Penh')::date then 'The event date has passed'
      when r.status = 'info' and (select max(asked_at) from public.info_requests where request_id = r.id and answered_at is null) < now() - interval '7 days' then 'No answer to our question' end;
    if why is not null then
      update public.offers set status = 'ended' where request_id = r.id and status = 'open';
      update public.requests set end_reason = why where id = r.id;
      perform public.move_request(r.id, 'closed', 'closed', 'system', null, null, why); n := n + 1;
    elsif r.status = 'offered' then
      update public.offers set status = 'ended' where request_id = r.id and status = 'open' and ends_at < now() returning id into o;
      if found then perform public.move_request(r.id, 'expired', 'offer_ended', 'system', null, null, null, o); n := n + 1; end if;
    end if;
  end loop;
  return n;
end $$;

-- the timer calls this once a day. Requests, chats, files and failed jobs stay
create function public.clean_old() returns int
language plpgsql set search_path = '' as $$
declare a int; b int;
begin
  delete from public.telegram_updates where received_at < now() - interval '30 days'; get diagnostics a = row_count;
  delete from public.processing_jobs where state = 'done' and created_at < now() - interval '30 days'; get diagnostics b = row_count;
  return a + b;
end $$;

-- how many files were sent today in Cambodia. A failed read does not count
create function public.files_today(p_organizer uuid, out proposals int, out wrong int)
language sql stable set search_path = '' as $$
  select count(*) filter (where state in ('waiting','reading','proposal'))::int, count(*) filter (where state = 'not_proposal')::int
  from public.proposal_files where organizer_id = p_organizer
    and created_at >= date_trunc('day', now() at time zone 'Asia/Phnom_Penh') at time zone 'Asia/Phnom_Penh'
$$;

-- 10. SECURITY ---------------------------------------------------------
-- closed to the browser. Only FastAPI, with the secret key, can read or write
do $$ declare t record; begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
    execute format('revoke all on public.%I from anon, authenticated', t.tablename);
  end loop;
end $$;
revoke execute on all functions in schema public from public, anon, authenticated;
grant select, insert, update, delete on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;

-- 11. FIRST DATA -----------------------------------------------------------
insert into public.rules_versions default values;
insert into public.settings default values;
insert into public.bot_answers (question, answer, show_as_button) values
  ('What does Grab sponsor?', 'We support university, community and public events with promo codes, pickup points or sponsorship.', true),
  ('What are the requirements?', 'One PDF with the date, venue, number of people and the support you need.', true),
  ('How long does review take?', 'We review proposals in order and reply here when ready.', true),
  ('What does Grab get in return?', 'Usually branding, social media posts, a booth or promo code use.', true),
  ('How do I send a proposal?', 'Tap Send a proposal in the menu and attach your PDF.', false),
  ('What file can I send?', 'A PDF, up to 20 MB.', false),
  ('How many proposals can I send?', 'Up to 3 a day. Please check that each file is the correct one.', false),
  ('Which language can I use?', 'English only for now.', false),
  ('What happens after I send it?', 'We check the details with you, then our team reviews it and replies here.', false),
  ('How long do I have to answer an offer?', '7 days. We send one reminder before it ends.', false),
  ('Can I ask for a different offer?', 'Yes. Tap Counter and tell us what you would like.', false),
  ('Why was my proposal declined?', 'The reason is in the message we sent you. You are welcome to send another event.', false)
;

commit;
