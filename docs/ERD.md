# Database

The database is three files, run in this order: `001_init.sql`, `002_ai_rules.sql`, then `003_fact_check.sql`, all in `db/migrations/`. **FS1 still has to write 003 (task 3.4).** Until then, `requests.fact_check` and the `fact_check` job do not exist. Every table and column is explained on the [Database plan](https://claude.ai/artifact/H5nSu91NgB6JbHXtPaMdRJ) page. If they ever disagree, the SQL files are right.

19 tables, 193 columns, 31 links. "Optional" means the column can be empty. `auth_users` belongs to Supabase, so never create it.

```mermaid
---
config:
  theme: base
---
erDiagram
  auth_users ||--o| staff : "signs in as"
  staff |o--o{ staff : "updates"
  organizers ||--o| conversations : "has"
  staff |o--o{ rules_versions : "creates"
  staff |o--o{ settings : "updates"
  staff |o--o{ admin_log : "changes"
  organizers ||--o{ proposal_files : "uploads"
  organizers ||--o{ drafts : "fills in"
  proposal_files ||--o| drafts : "read into"
  organizers ||--o{ requests : "owns"
  proposal_files ||--o| requests : "confirmed as"
  rules_versions |o--o{ requests : "scores"
  requests ||--o{ request_packages : "has"
  requests ||--o{ offers : "gets"
  staff ||--o{ offers : "sends"
  requests ||--o{ request_events : "history"
  staff |o--o{ request_events : "decides"
  offers |o--o{ request_events : "recorded in"
  request_packages |o--o{ request_events : "chosen in"
  organizers ||--o{ messages : "chats in"
  requests |o--o{ messages : "about"
  offers |o--o{ messages : "mentioned in"
  staff |o--o{ messages : "writes"
  messages |o--o{ messages : "reply to"
  staff |o--o{ messages : "handles"
  requests ||--o{ info_requests : "asked in"
  staff ||--o{ info_requests : "asks"
  messages |o--o{ info_requests : "answers"
  staff |o--o{ bot_answers : "updates"
  organizers ||--o{ bot_questions : "asks"
  processing_jobs |o--o{ ai_runs : "logs"
  staff:::people {
    uuid user_id PK, FK "same ID as Supabase sign-in"
    text email UK
    text display_name
    text role "reviewer, admin; default reviewer"
    timestamptz joined_at "empty = invited, not signed in yet; optional"
    timestamptz disabled_at "access turned off, never deleted; optional"
    uuid updated_by FK "optional"
    timestamptz created_at
  }
  organizers:::people {
    uuid id PK
    bigint tg_chat_id UK "Telegram identity, no password"
    text contact_name "asked once, in one message; optional"
    text org_name "asked once; optional"
    text phone "asked once; optional"
    timestamptz created_at
  }
  conversations:::chat {
    uuid organizer_id PK, FK
    text step "where the bot is now; default menu"
    jsonb data "small notes for this step"
    boolean paused "default false"
    timestamptz quiet_until "messages go straight to staff until then; optional"
    timestamptz busy_told_at "busy message is sent once; optional"
    timestamptz archived_at "optional"
    timestamptz updated_at
  }
  rules_versions:::rules {
    int version PK
    smallint audience_fit "weight; default 30"
    smallint mobility_demand "weight; default 25"
    smallint measurable_value "weight; default 20"
    smallint brand_visibility "weight, all four total 100; default 25"
    smallint min_weeks "rule, only a warning; default 4"
    int min_people "not used any more, see D-61"
    text_array cities "rule, all 25 provinces and cities"
    smallint low_score_below "low scores go to the bottom; default 60"
    uuid created_by FK "optional"
    timestamptz created_at
    smallint reach_percent "not used any more, see D-61"
    text_array event_types "rule, the types on our list"
  }
  settings:::rules {
    smallint id PK "always one row"
    numeric monthly_budget "counted in the month of approval; default 25000"
    smallint max_proposals_per_day "default 3"
    smallint max_wrong_files_per_day "default 3"
    smallint offer_days "counted from delivery; default 7"
    smallint quiet_hours "after a staff reply; default 24"
    smallint contact_days "default 3"
    boolean group_alerts "staff group gets alerts only; default true"
    uuid updated_by FK "optional"
    timestamptz updated_at
  }
  admin_log:::rules {
    bigint id PK
    text what "what was changed"
    uuid staff_id FK "optional"
    jsonb before "optional"
    jsonb after
    timestamptz created_at
  }
  proposal_files:::proposal {
    uuid id PK
    uuid organizer_id FK
    text r2_key UK "place in the private R2 bucket"
    text file_name
    int bytes "up to 20 MB"
    text sha256 "finds the same file sent again"
    text state "waiting, reading, proposal, not_proposal, failed; default waiting"
    jsonb ai_result "Gemini result with the score details, read only once; optional"
    timestamptz created_at
  }
  drafts:::proposal {
    uuid id PK
    uuid organizer_id FK
    uuid file_id FK, UK
    jsonb fields "details found so far"
    text_array missing "asked in one message"
    text status "open, confirmed, dropped; default open"
    timestamptz created_at
    timestamptz updated_at
  }
  requests:::request {
    uuid id PK
    text code UK "starts at R1001"
    uuid organizer_id FK
    uuid file_id FK, UK
    text contact_name "copy at Confirm"
    text org_name "copy at Confirm"
    text phone "copy at Confirm"
    text name
    text event_type
    text city
    date event_date
    text venue
    int people
    numeric support_amount "0 = no money, lowest price with packages"
    text support_note "needed when the amount is 0"
    text status "submitted, info, offered, in_discussion, expired, approved, declined, closed; default submitted"
    timestamptz status_at
    timestamptz staff_reminded_at "optional"
    smallint score "0 to 100, given by code; optional"
    jsonb score_parts "points for each part; optional"
    jsonb rule_checks "the three rules on that day; optional"
    int rules_version FK "optional"
    jsonb advice "Jev suggestion and reasons, never an amount; optional"
    jsonb fact_check "links found online, only information, added in 003; optional"
    numeric agreed_amount "final amount; optional"
    text agreed_includes "optional"
    timestamptz approved_at "gives the budget month; optional"
    text end_reason "why it was declined or closed; optional"
    timestamptz submitted_at
  }
  request_packages:::request {
    bigint id PK
    uuid request_id FK
    smallint position "order in the PDF"
    text name
    numeric amount "price is always needed"
    text includes
  }
  offers:::decision {
    uuid id PK
    uuid request_id FK
    numeric amount "cannot change after sending"
    text includes
    text status "open, accepted, countered, declined, ended; default open"
    uuid sent_by FK "staff who sent it"
    timestamptz created_at
    timestamptz delivered_at "optional"
    timestamptz ends_at "7 days from delivery, or from sending if not delivered"
    timestamptz reminded_at "one reminder only; optional"
    numeric counter_amount "organizer counter; optional"
    text counter_includes "organizer counter; optional"
    timestamptz answered_at "optional"
  }
  request_events:::decision {
    bigint id PK
    uuid request_id FK
    text kind "submitted, approved, offer_sent, info_asked, and 9 more"
    text actor "organizer, staff, system"
    uuid staff_id FK "who made the decision; optional"
    text from_status "optional"
    text to_status
    numeric amount "optional"
    uuid offer_id FK "optional"
    bigint package_id FK "optional"
    text note "reason, needed for a staff decline; optional"
    timestamptz created_at
  }
  messages:::chat {
    bigint id PK
    uuid organizer_id FK
    uuid request_id FK "optional"
    uuid offer_id FK "optional"
    text sender "organizer, staff, bot"
    uuid staff_id FK "optional"
    text kind "message, button, typed_offer, counter_offer, and 3 more; default message"
    text body
    bigint reply_to FK "optional"
    boolean needs_reply "waiting for staff; default false"
    timestamptz handled_at "optional"
    uuid handled_by FK "optional"
    bigint tg_message_id "Telegram message ID; optional"
    text delivery "waiting, sent, failed; default sent"
    timestamptz created_at
  }
  info_requests:::decision {
    bigint id PK
    uuid request_id FK
    text question
    uuid asked_by FK
    timestamptz asked_at
    timestamptz reminded_at "after 2 days, closes after 7; optional"
    timestamptz answered_at "optional"
    bigint answer_id FK "optional"
  }
  bot_answers:::chat {
    bigint id PK
    text question
    text answer
    text other_words "other ways to ask it"
    boolean show_as_button "default false"
    smallint position "default 100"
    timestamptz removed_at "hidden, not deleted; optional"
    uuid updated_by FK "optional"
    timestamptz updated_at
  }
  bot_questions:::chat {
    bigint id PK
    uuid organizer_id FK
    text question
    text result "answered, unknown, offer, off_topic, and 6 more"
    bigint_array answer_ids "IDs of the saved answers used"
    boolean sent_to_staff "default false"
    timestamptz done_at "admin added the answer; optional"
    timestamptz created_at
  }
  telegram_updates:::jobs {
    bigint update_id PK "stops the same message twice"
    timestamptz received_at
    timestamptz handled_at "optional"
    text error "optional"
  }
  processing_jobs:::jobs {
    bigint id PK
    text kind "read_proposal, score_request, advice, fact_check, send_message, tell_event, group_alert"
    text unique_key UK "stops the same job twice"
    jsonb input
    text state "waiting, running, done, failed; default waiting"
    smallint tries "default 0"
    timestamptz run_after
    timestamptz started_at "finds a stuck job; optional"
    text error "optional"
    timestamptz created_at
  }
  ai_runs:::jobs {
    bigint id PK
    bigint job_id FK "empty after the job is deleted; optional"
    text step "read_proposal, match_question, advice, draft_message, fact_check"
    text model
    text prompt_version
    boolean ok
    int ms "optional"
    int tokens_in "optional"
    int tokens_out "optional"
    text error "optional"
    timestamptz created_at
  }
  auth_users:::outside {
    uuid id PK "managed by Supabase Auth, not our table"
  }
  classDef people fill:#DCEBFA,stroke:#1F6FB2,stroke-width:2px,color:#1A202C
  classDef chat fill:#FDE3EF,stroke:#B83280,stroke-width:2px,color:#1A202C
  classDef proposal fill:#FFF0CC,stroke:#B7791F,stroke-width:2px,color:#1A202C
  classDef request fill:#DDF3E0,stroke:#2F855A,stroke-width:2px,color:#1A202C
  classDef decision fill:#FFE0D1,stroke:#C05621,stroke-width:2px,color:#1A202C
  classDef rules fill:#E9E0FA,stroke:#6B46C1,stroke-width:2px,color:#1A202C
  classDef jobs fill:#E2E8F0,stroke:#4A5568,stroke-width:2px,color:#1A202C
  classDef outside fill:#FFFFFF,stroke:#718096,stroke-width:2px,color:#1A202C
```

**Colors:** blue = people, pink = chat and bot, yellow = proposal before Confirm, green = confirmed request, orange = decisions, purple = rules and settings, gray = background jobs.

## Functions: one for each step
Call them only through `backend/app/services/supabase.py`. Never change these rows in another way.

| Step | Function | It also checks |
|---|---|---|
| Confirm a proposal | `confirm_draft` | Nothing is missing, every package has a price, the date is in the future |
| Approve | `approve_request` | The amount comes from the database, budget |
| Approve their counter | `approve_counter` | It is the newest offer, budget |
| Counter offer, or the last offer again | `send_offer` | Budget, and "use Approve" when it is the same |
| Telegram delivered the offer | `offer_delivered` | The 7 days start again from now, until 23:59 |
| Ask for info | `ask_info` | An open offer stays open |
| Decline | `decline_request` | A reason |
| Accept, decline or counter an offer | `accept_offer`, `decline_offer`, `counter_offer` | The Telegram chat owns the offer |
| Answer our question | `answer_info` | The chat owns the request |
| Still interested | `still_interested` | The offer has ended |
| Every minute | `close_due` | Ends offers, closes unanswered and past requests |
| Once a day | `clean_old` | Deletes updates and finished jobs older than 30 days |
| Daily limits | `files_today` | Counts by the day in Cambodia |
| Budget | `budget_left` | Approved this month and held by open offers |

Every decision also adds a row to `request_events` and a `tell_event` job. The job runner reads the event and tells the organizer or the staff group.

## JSON columns
| Column | Shape |
|---|---|
| `proposal_files.ai_result` | `ProposalRead` in `backend/app/models/proposal.py`, with `score_facts` for the score and `rival_app` |
| `drafts.fields` | `name, event_type, city, event_date, venue, people, support_amount, support_note, packages[{name, amount, includes}]` |
| `requests.score_parts` | `{"audience_fit": 15, "mobility_demand": 15, "measurable_value": 20, "brand_visibility": 25}`, after the weights |
| `requests.rule_checks` | `[{"rule": "event_type", "ok": false, "text": "Event type: Wedding"}]`, always the three rules |
| `requests.advice` | `Advice` in `backend/app/models/advice.py` |
| `requests.fact_check` | `FactCheck` in `backend/app/models/fact_check.py`. See the sample answer in `API.md` |

The AI read says `type` and `date`. The draft says `event_type` and `event_date`, the same as the `requests` table.

A `proposal_files` row that is `waiting` and has no `read_proposal` job is waiting in line.

## Test it
```bash
cd db/tests && npm ci && npm test
```
It runs the whole flow on a small database inside Node: 92 checks. It never touches Supabase. Add a check here for every change.

## Change it
Add a new file with the next number. Never edit a file that has been run. Add columns, don't rename or remove them. Only FS1 merges migrations.
