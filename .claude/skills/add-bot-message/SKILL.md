---
name: add-bot-message
description: Use when adding or changing anything the Telegram bot says, asks or shows as a button.
---
1. Put the text in `backend/app/bot/messages.py`, nowhere else. Say when it is used in `docs/BOT-MESSAGES.md`.
2. Write short, polite, simple English. One idea per message. Say what to do next.
3. Ask for everything that is needed in one message. Ask again only for what is missing.
4. Always give a way out: "Back to menu", or `/menu`.
5. Never show a score, the budget or another organizer.
6. For buttons, check that the request belongs to this chat, and that the offer is still open.
7. Add a test with the exact text, and one for a wrong or late answer.
