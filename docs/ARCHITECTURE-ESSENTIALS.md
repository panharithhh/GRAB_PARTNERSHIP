# Architecture essentials

One page. Read this before every task.

1. **Telegram for organizers, portal for staff.** The staff group gets alerts only.
2. **FastAPI is the only door to the data.** The portal uses Supabase for sign-in only, never to read tables.
3. **Code scores, Jev advises, staff decide.** A missed rule or a risk is a warning. Nothing is hidden. AI never suggests an amount.
4. **One AI read per PDF.** It returns: is it a proposal, is it one event, event details, support amount, packages, the details for the score, another ride app. Save all of it in `proposal_files.ai_result`, because the PDF is never read again.
5. **The amount always comes from the database.** The portal sends only a package id, or the id of the countered offer. Database functions approve and hold the money, one at a time.
6. **Save first, then send.** Every message is saved before it goes to Telegram.
7. **Slow work goes to `processing_jobs`.** Try 3 times. If the PDF still can’t be read, the bot asks for it again. Each job has a unique key, so it never runs twice.
8. **Reminders run in the backend on a schedule**, not when someone opens a page.
9. **Files are private in R2.** The backend checks the sign-in, then shows the file. After 30 days files move to cheaper storage by themselves.
10. **Every status change saves who and when**, in `request_events`.
11. **One step = one database function.** For example `approve_request`. It saves the decision, the history and the "tell the organizer" job together, or nothing.
12. **The online check is only information.** It shows links about the event and the organization. It never calls an event fake, changes the score or hides a button.

## Models
| Job | Model |
|---|---|
| Read the PDF, match questions | Gemini 3.5 Flash-Lite |
| Advice for staff | Jev 1.16, through OpenRouter. LangGraph runs the steps |
| Online check, after Confirm | Tavily searches the web, Gemini 3.5 Flash-Lite picks the results that match |
| Draft for "Ask for info" or a counter offer, only when staff tap "Write a draft" (later) | Gemini 3.5 Flash-Lite |

## Statuses
| Staff see | Code | Next |
|---|---|---|
| To review | `submitted` | approved, offered, info, declined, closed |
| Waiting for info | `info` | submitted, offered, declined, closed |
| Offer sent | `offered` | approved, in_discussion, declined, expired |
| In discussion | `in_discussion` | approved, offered, declined, closed |
| Offer ended | `expired` | offered, in_discussion, declined, closed |
| Approved, Declined, Closed | `approved`, `declined`, `closed` | none |

Asking for info during an open offer or a discussion does not change the status. An event date that passes can close any open request.
