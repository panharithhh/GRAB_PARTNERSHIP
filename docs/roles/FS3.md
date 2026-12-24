# FS3, Telegram bot

**You own:** the bot, its messages and buttons, PDF upload and storage, daily limits and staff group alerts.

**You give:** FS1 confirmed proposals.

**You need:** AI1 the PDF result and the question match. Until then, use a fixed sample result.

**Your folders:** `backend/app/bot/`, `services/storage.py`, `services/telegram.py`, `services/limits.py`, `api/v1/webhooks.py`. To change another folder, ask its owner.

Do the tasks in order. Ask the AI for a plan before it writes code.

## Stage 1: one full path, by Sunday 27 December

### 1.1 Telegram and file storage
```
Read AGENTS.md first. Read docs/ARCHITECTURE.md. Build services/telegram.py (send a message, send buttons, remove buttons, download a file) and services/storage.py (save and read a private PDF in R2). The file name is proposals/{organizer_id}/{file_id}.pdf. Save tg_message_id when Telegram confirms. Add tests without real services.
```
| | |
|---|---|
| Files | `services/telegram.py`, `services/storage.py` |
| Test | 2.2 to 2.5 |
| Done when | The bot answers /start, and a PDF is saved in R2 |
| Waiting for someone? | FS1 1.1 for the keys. Use a test bot |

### 1.2 Menu and contact details
```
Read AGENTS.md first. Read docs/BOT-MESSAGES.md. Build the menu, /start, /menu, and the contact details in one message. Ask again only for what is missing. Save the current step in conversations, so a restart loses nothing. All text comes from bot/messages.py. Add tests.
```
| | |
|---|---|
| Files | `bot/handlers.py`, `bot/buttons.py`, `bot/parse_answers.py` |
| Test | 1.1 to 1.8, 10.14 |
| Done when | Name, organization and phone are saved once |
| Waiting for someone? | Nobody |

### 1.3 Receive a PDF
```
Read AGENTS.md first. Build the PDF step: check type and 20 MB before downloading, check the daily limits with files_today, save it, then add a read_proposal job. Several PDFs wait in line. A wrong file gets NOT_PROPOSAL, a long deal gets NOT_ONE_EVENT. Both count as a wrong file, not as one of the 3 proposals. A file that can't be read gets CANT_READ and does not count at all.
```
| | |
|---|---|
| Files | `bot/handlers.py`, `services/limits.py` |
| Test | 2.1 to 2.10, 2.14 to 2.16, 2.18, 2.19 |
| Done when | A good PDF starts the read, a photo gets a polite no |
| Waiting for someone? | AI1 1.2, use a fixed ProposalRead |

### 1.4 Missing details, summary and Confirm
```
Read AGENTS.md first. Ask for everything missing in one message, with the support amount and the price of each package that has none. Then show the summary with Confirm and Edit. Confirm calls supabase.confirm_draft. Never guess a value. Add tests with the exact texts.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 3.1 to 3.15 |
| Done when | A confirmed proposal appears in the portal |
| Waiting for someone? | Nobody |

### 1.5 Tell the organizer and the staff group
```
Read AGENTS.md first. Build the tell_event and group_alert jobs with FS1. Read the event from request_events and send the correct text from bot/messages.py. The alert has a link to the request. An approval says when Grab will contact them.
```
| | |
|---|---|
| Files | `bot/`, a small part of `services/jobs.py` with FS1 |
| Test | 4.4, 4.5, 3.11 |
| Done when | Staff approve in the portal, and the message arrives in Telegram |
| Waiting for someone? | FS1 1.2 |

## Stage 2: offers and questions, by Friday 1 January

### 2.1 Offers
```
Read AGENTS.md first. Build the offer message with Accept, Counter and Decline. After it is sent, call offer_delivered. A counter needs an amount and what is included, then a summary to confirm. Decline asks "Are you sure?" once. Remove old buttons. Every call sends the chat id, so another chat can not answer.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 5.1 to 5.17, 10.8, 10.15 |
| Done when | Every offer case works in Telegram |
| Waiting for someone? | Nobody. The database functions work |

### 2.2 Questions and Ask Grab
```
Read AGENTS.md first. Read docs/BOT-MESSAGES.md, "What the bot answers". Private questions are blocked before AI. Then call match_question. Send the saved answer word for word. If none fits, offer Ask Grab. Save each question in bot_questions.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 7.1 to 7.9, 7.19 to 7.23 |
| Done when | The bot never writes its own answer |
| Waiting for someone? | AI1 2.1, use the buttons only |

### 2.3 Offers typed in the chat
```
Read AGENTS.md first. Read "An offer typed in the chat" in docs/BOT-MESSAGES.md. When match_question says "offer", check the request status in the database and follow the table.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 5.20, 7.24, 7.25 |
| Done when | The offer shows on the request and in Chat |
| Waiting for someone? | AI1 2.1 |

### 2.4 Answer our question
```
Read AGENTS.md first. Build the Answer button for Ask for info with answer_info, and the reply while a staff chat is open.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 4.11, 4.12, 7.10 to 7.12 |
| Done when | The answer goes back to the request |
| Waiting for someone? | Nobody |

## Stage 3: waiting rules and fixes, by Tuesday 5 January

### 3.1 Reminders in Telegram
```
Read AGENTS.md first. Send the reminder and closing texts with FS1. Each one only once.
```
| | |
|---|---|
| Files | `bot/messages.py`, `services/reminders.py` with FS1 |
| Test | 6.1 to 6.6 |
| Done when | Each reminder arrives once |
| Waiting for someone? | FS1 3.1 |

### 3.2 Things people do by mistake
```
Read AGENTS.md first. Help me test the bot like a careless user: a voice message, Khmer text, two PDFs at once, old buttons, long text, leaving in the middle. List what breaks, then fix it.
```
| | |
|---|---|
| Files | `bot/` |
| Test | 1.6, 2.5, 2.9 to 2.17, 3.10, 5.8 |
| Done when | The bot is never silent |
| Waiting for someone? | Nobody |
