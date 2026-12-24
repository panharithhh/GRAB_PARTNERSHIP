# Folder structure

A starting point. It can change, but write the change in `DECISIONS.md` first.

```
event-partner/
├── START-HERE.md           open this first
├── README.md               short summary and links
├── AGENTS.md  CLAUDE.md    rules for AI tools
├── .claude/skills/         small guides for AI tools
├── .github/                tests, key scan, pull request checklist
├── docs/                   all documents
│   └── roles/              one guide for each role, with prompts
│
├── backend/                FastAPI and the Telegram bot
│   ├── app/
│   │   ├── main.py         starts the app
│   │   ├── config.py       reads the settings
│   │   ├── security.py     who is calling
│   │   ├── api/v1/         one file for each group of endpoints      FS1
│   │   ├── services/       database, files, jobs, reminders          FS1
│   │   ├── bot/            messages, buttons, steps                  FS3
│   │   ├── ai/             read the PDF, match questions, advice     AI1, AI2
│   │   └── models/         fixed shapes for data                     FS1, AI1
│   └── tests/
│
├── frontend/               Next.js staff portal                      FS2
│   ├── AGENTS.md           design rules. AI reads it before any page
│   ├── app/
│   │   ├── globals.css     colours for light and dark, font
│   │   ├── design/         every part with sample data, not on the live site
│   │   ├── login/          sign in
│   │   └── (staff)/        pages for signed-in staff
│   │       ├── requests/   list, and [id] for one request
│   │       ├── chat/  budget/  scoring/
│   │       └── admin/      dashboard, bot answers, staff, settings
│   ├── components/         our parts, like StatusBadge.tsx
│   │   └── ui/             shadcn parts, like button.tsx
│   ├── components.json     settings for the shadcn command
│   ├── public/             logo.svg
│   └── lib/                api.ts, supabase.ts, status.ts, format.ts, utils.ts
│
├── db/
│   ├── migrations/         001_init, 002_ai_rules, 003 ...            FS1
│   └── tests/              runs the whole flow, no real database     FS1
└── samples/                made-up proposals and correct answers     AI1
```

## Where do I put it?
| I am adding | Put it in |
|---|---|
| A text the organizer sees | `backend/app/bot/messages.py`, and `docs/BOT-MESSAGES.md` |
| A Telegram button | `backend/app/bot/buttons.py` |
| A database query | `backend/app/services/supabase.py` |
| An endpoint | `backend/app/api/v1/`, and `docs/API.md` |
| A prompt, or a call to Gemini or Jev | `backend/app/ai/` |
| A rule for the score | `backend/app/services/scoring.py` |
| A portal page | `frontend/app/(staff)/` |
| Something two pages use | `frontend/components/`, and show it in `app/design/` |
| A shadcn part | `npx shadcn@latest add <name>` puts it in `frontend/components/ui/` |
| A colour or font | `frontend/app/globals.css`, and `frontend/AGENTS.md` |
| A call to the backend | `frontend/lib/api.ts` |
| A new table or column | A new file in `db/migrations/`, and `docs/ERD.md` |

## Three rules
1. Each role works mostly in its own folder. This avoids conflicts.
2. `bot/` and `api/` do not talk to the database directly. They call `services/`.
3. The frontend has no business rules. It shows data and sends the choice.
