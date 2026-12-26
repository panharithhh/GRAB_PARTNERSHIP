# FS1, backend

**You own:** database, API, score, budget, jobs and reminders.

**You give:** FS2 the endpoints, FS3 a safe way to save each step.

**You need:** AI1 the PDF result, AI2 the advice.

**Your folders:** `db/`, `backend/app/api/`, `backend/app/services/` (not `storage.py`, `telegram.py`, `limits.py`). To change another folder, ask its owner.

Do the tasks in order. Ask the AI for a plan before it writes code.

## Stage 1: one full path, by Sunday 27 December

### 1.1 Accounts, database and backend online
```
Read AGENTS.md first. Read docs/SETUP.md. Help me do steps 1, 2, 4 and 5, one at a time. Explain what I click. Never ask me to paste a key in this chat.
```
| | |
|---|---|
| Files | none, only settings |
| Test | `check_rls.sql` returns no rows. `/health` works on the Render address |
| Done when | Everyone has the project URL, and FS2 has the publishable key |
| Waiting for someone? | Nobody. **Do this first, others need it** |

### 1.2 The job runner and the score
```
Read AGENTS.md first. Read docs/ERD.md and backend/app/services/scoring.py. Build services/jobs.py: take waiting jobs from processing_jobs, run them, try 3 times, and find jobs that stopped in the middle with started_at. Two runs at the same time must not take the same job. FS3 adds the read_proposal job with the key read_proposal:{file_id} and the input {"file_id": "..."}. Send it to AI1's function in ai/read_proposal.py. Then build the score_request job: read score_facts from proposal_files.ai_result, use points, score and rule_checks from scoring.py with the newest rules_versions, save score, score_parts, rule_checks and rules_version. After it, add an advice job and a group_alert job. The alert must go out even if the advice fails. Call the runner from /internal/run-jobs. Add tests without real services.
```
| | |
|---|---|
| Files | `services/jobs.py`, `services/supabase.py`, `api/v1/internal.py` |
| Test | 4.3, 4.27, 10.7 |
| Done when | A confirmed proposal gets a score within a minute |
| Waiting for someone? | Insert a draft by hand and call `confirm_draft` |

### 1.3 Lists for the portal
```
Read AGENTS.md first. Read docs/API.md. Build GET /me, GET /requests and GET /requests/{id} with exactly the names in "Sample answers". Low scores come last. Staff sign-in is required. The answer must never include a secret or another organizer. Add tests.
```
| | |
|---|---|
| Files | `api/v1/requests.py`, `services/supabase.py` |
| Test | 4.2, 9.1 to 9.3 |
| Done when | FS2 can show real requests |
| Waiting for someone? | Nobody |

### 1.4 Open the PDF
```
Read AGENTS.md first. Build GET /requests/{id}/file in api/v1/files.py. Check the staff sign-in, then return the PDF from private R2 through services/storage.py. No public link.
```
| | |
|---|---|
| Files | `api/v1/files.py` |
| Test | 4.1, 10.11 |
| Done when | The PDF opens for staff, and gives 401 after signing out |
| Waiting for someone? | FS3 builds `storage.py` in 1.1 |

## Stage 2: offers and questions, by Friday 1 January

### 2.1 Chat endpoints
```
Read AGENTS.md first. Read docs/API.md. Build the /conversations endpoints. A staff reply is saved in messages with delivery "waiting", so the database adds the send job by itself. It also sets quiet_until and clears needs_reply on the message it answers. Add tests.
```
| | |
|---|---|
| Files | `api/v1/conversations.py` |
| Test | 7.7, 7.10, 7.12, 7.16 |
| Done when | Staff can answer a question from the portal |
| Waiting for someone? | Nobody |

### 2.2 Budget and scoring pages
```
Read AGENTS.md first. Build GET /budget and GET /scoring. Everyone on the team can read them.
```
| | |
|---|---|
| Files | `api/v1/` |
| Test | 9.4, 9.5 |
| Done when | Numbers match `budget_left()` |
| Waiting for someone? | Nobody |

## Stage 3: waiting rules and fixes, by Tuesday 5 January

### 3.1 Reminders and closing
```
Read AGENTS.md first. Read "Requests that wait too long" in docs/PRD.md. Build services/reminders.py. Send each reminder only once: use staff_reminded_at, offers.reminded_at and info_requests.reminded_at. Call close_due() every minute and clean_old() once a day. Add tests with fixed dates.
```
| | |
|---|---|
| Files | `services/reminders.py` |
| Test | 6.1 to 6.6, 5.6 |
| Done when | Each reminder arrives once |
| Waiting for someone? | Nobody |

### 3.2 Admin endpoints
```
Read AGENTS.md first. Build the admin endpoints in docs/API.md, starting with scoring, settings and bot answers. Use admin_only on every one. A new scoring rule adds a row to rules_versions.
```
| | |
|---|---|
| Files | `api/v1/admin.py` |
| Test | 8.1, 8.2, 8.8 to 8.13, 10.3 |
| Done when | A reviewer gets 403 on every admin call |
| Waiting for someone? | Skip staff invites if time is short |

### 3.3 Security tests
```
Read AGENTS.md first. Read docs/SECURITY.md. Help me run cases 10.1 to 10.23 on the online app, one at a time. Report the real result of each.
```
| | |
|---|---|
| Files | tests only |
| Test | 10.1 to 10.23 |
| Done when | All pass, or are written down |
| Waiting for someone? | All |

### 3.4 Online check: database and job
```
Read AGENTS.md first. Read "Online check" in docs/ARCHITECTURE.md and the fact_check sample in docs/API.md. Add db/migrations/003_fact_check.sql: the column requests.fact_check (jsonb, can be empty), and fact_check in the allowed values of processing_jobs.kind and ai_runs.step. Do not edit 001 or 002. In services/jobs.py, add a fact_check job after the score, next to advice and group_alert, and call run_fact_check from ai/fact_check.py. None means the job is done, do not try again. Return fact_check in GET /requests/{id}. Add tavily_api_key to config.py, empty by default, and TAVILY_API_KEY to .env.example. Add tests, also in db/tests.
```
| | |
|---|---|
| Files | `db/migrations/003_fact_check.sql`, `services/jobs.py`, `services/supabase.py`, `api/v1/requests.py`, `config.py`, `.env.example` |
| Test | the new tests. Turn the key off: the score, the advice and the alert still work |
| Done when | `GET /requests/{id}` returns `fact_check`, and nothing waits for it |
| Waiting for someone? | AI2 3.3. Until then, use the sample in `docs/API.md` |
