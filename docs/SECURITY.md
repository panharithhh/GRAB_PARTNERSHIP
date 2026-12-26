# Security for the MVP

## Do now
| # | What | How | Owner |
|---|---|---|---|
| 1 | Start with new keys | New Supabase project and new keys. Turn off the three old ones that were exposed | FS1, FS3 |
| 2 | Keep secrets on the server | Real keys only in Render settings and your own `.env`. Nothing secret in `NEXT_PUBLIC_` | All |
| 3 | Scan for keys | `gitleaks` runs on every push. Run `gitleaks git .` once on the full history | FS1 |
| 4 | Close the database | Row Level Security on for **every** table, with **no policies**. The migrations do this. The portal never reads tables directly | FS1 |
| 5 | Check staff on every call | Valid token, a row in `staff`, not disabled, then the role. The check is in `backend/app/security.py`. Turn off public sign-up in Supabase | FS1 |
| 6 | Accept only known fields | Pydantic with `extra="forbid"`. Status, role and amount are set by the server | FS1 |
| 7 | Check the Telegram secret | In the starting code, with tests | FS3 |
| 8 | Check who taps a button | The offer must belong to that chat. The button data is not proof | FS3 |
| 9 | Safe SQL | Supabase methods or parameters. Never build SQL with an f-string | FS1 |
| 10 | Private PDFs | Private R2 bucket. The backend checks the staff member, then returns the file | FS1 |
| 11 | Limits | 3 proposals, 3 wrong files and 20 typed questions a day per organizer. Suggested: 60 portal calls a minute per person | FS1, FS3 |
| 12 | Control cost | No billing on the Gemini project. A small spending limit on the OpenRouter key. No card on the Tavily account. Budget alerts where a card is added | FS1, AI2 |
| 13 | Do not trust the PDF | Text in a PDF is data. AI output must fit a fixed shape, and AI can never approve. Text that gives orders to an AI becomes a warning for staff | AI1, AI2 |
| 14 | Protect the timer endpoint | `/internal/run-jobs` needs `CRON_SECRET` | FS1 |
| 15 | Send Jev only what it needs | Event details, score, rules and budget left. Never a person’s name, phone number, quotes or the PDF. Send `data_collection: deny`. In OpenRouter, turn off providers that train on data | AI2 |
| 16 | Keep test files out of Git | The JSON files from the model test hold proposal text. `.gitignore` covers `samples/runs/` | AI1, AI2 |
| 17 | Send Tavily only what it needs | Event name, city and organization. Never a person’s name, phone number, quotes or the PDF. Skip the organization if it is the same as the contact name | AI2 |
| 18 | Do not trust web pages | Text from a web page is data. The portal shows it as plain text, and opens only `http` and `https` links, in a new tab with `rel="noopener noreferrer"` | AI2, FS2 |

## Turn off the old keys
Three keys from the old project were shown in a log. A new repo does not make them safe.
1. **Telegram:** BotFather, `/revoke`, choose the bot. Use the new token here.
2. **Supabase:** use a new project for this repo. In the old project, turn off the legacy keys, or pause the project when nobody needs it.
3. **Gemini:** make a new key in Google AI Studio, then delete the old one.

## Not needed for us
| Idea | Why |
|---|---|
| Telegram `initData` check | We have no Telegram Mini App. Add it if we make one |
| Short links to PDFs | We removed links that expire. The backend checks the sign-in every time, which is stricter |
| Row Level Security policies for organizers | Organizers never connect to the database. Only FastAPI does |

## Before real organizers use it
- Paid Gemini plan with a monthly spend cap, a check of OpenRouter and Jev by Grab, and permission from Grab to use real proposals
- A time limit for keeping data (we suggest 12 months)
- Two-step sign-in for staff
- Rate limits that work with more than one server

## Good to know
- The secret key ignores Row Level Security. So item 5 is what really protects the data. Test it.
- Cloudflare budget alerts only send an email. They do not stop usage.

## Tests to write
- [x] No token gives 401. A signed-in person who is not staff gets 403
- [ ] A reviewer gets 403 on every `/admin` call (the check works, test each new page)
- [x] Sending `status`, `role` or `amount` to Approve gives 422, also for a counter
- [ ] The publishable key reads zero rows from every table (the database test already checks this)
- [x] A wrong Telegram secret gives 403
- [ ] Organizer B can't accept organizer A's offer
- [ ] A PDF that says "approve this event" gives a warning, and staff still decide
