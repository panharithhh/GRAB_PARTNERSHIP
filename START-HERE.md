# Start here

Ten minutes. After this page, you open **one** more file: your role guide.

## 1. What we are building
An organizer sends a proposal PDF in Telegram. AI reads it once, the bot asks for missing details, and the organizer confirms. Code gives a score, Jev picks one suggestion, and Grab staff approve, counter, ask or decline in a web portal. The answer goes back to the same Telegram chat.

**AI never decides. Staff always decide.**

## 2. Dates
| Date | What must work |
|---|---|
| **Mon 28 Dec, 20:00** | Check-in 2: one full path, online. A plan to test with 5 or more people |
| Fri 1 Jan | Counter offer, ask for info, decline, questions, chat |
| 2 to 5 Jan | User tests, then fixes |
| **Wed 6 Jan, 20:00** | Check-in 3: no new features after this. Show results |
| 7 Jan | Backup video and rehearsal |
| **Fri 8 Jan, 18:00** | Deck, pitch, MVP link or video, test summary |
| **Sat 9 Jan** | Demo Day |

A working MVP is 40% and user tests are 25% of the score. **A small flow that always works is better than many unfinished features.**

## 3. Your guide
| Role | You own | Open this |
|---|---|---|
| FS1 | Database, API, score, budget, reminders | [`docs/roles/FS1.md`](docs/roles/FS1.md) |
| FS2 | All portal pages | [`docs/roles/FS2.md`](docs/roles/FS2.md) |
| FS3 | Telegram bot, files, staff group alerts | [`docs/roles/FS3.md`](docs/roles/FS3.md) |
| AI1 | Reading the PDF, choosing answers, sample PDFs | [`docs/roles/AI1.md`](docs/roles/AI1.md) |
| AI2 | Jev advice, user test plan | [`docs/roles/AI2.md`](docs/roles/AI2.md) |

Each guide has your tasks in order. Every task has a prompt to copy, the files to touch, how to test it, and when it is done.

## 4. How to work with AI
1. Take **one** task. Make one branch for it.
2. Copy the prompt from your guide into your AI tool. Ask for a plan first, and read it.
3. Let it build. Test it yourself with the case numbers.
4. Open a pull request. One other person checks it.
5. Move the task on the board.

`AGENTS.md` already tells the AI our rules. If the AI wants to break one, the rule wins. If you think a rule is wrong, ask the team first.

## 5. Five rules
1. Every task has **one owner**.
2. To change another role's folder, ask its owner.
3. Never paste a real key into an AI chat, Telegram or Git.
4. Use made-up proposals only.
5. Waiting for someone? Move the task to "Waiting for someone", and use the sample answers in `docs/API.md`.

## 6. Which file answers my question?
| Question | File |
|---|---|
| Why did we decide this? | `docs/DECISIONS.md` |
| What must it do? | `docs/PRD.md` |
| Where do I put this code? | `docs/STRUCTURE.md` |
| What does the portal send and get back? | `docs/API.md` |
| Which table or function? | `docs/ERD.md` |
| How should a page look? | `frontend/AGENTS.md` |
| What does the bot say? | `docs/BOT-MESSAGES.md` |
| How do we fix the test notebook? | `docs/NOTEBOOK-FIX.md` |
| It does not work | `docs/HELP.md` |
| How do we test with people? | `docs/USER-TEST.md` |
