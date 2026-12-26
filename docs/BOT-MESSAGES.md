# Bot messages

**The texts are in one place: `backend/app/bot/messages.py`.** This page says when to use each one. To change a text, change it there. English only, short and polite.

## What the bot answers
Check in this order.

| # | The organizer asks | What happens | Name in `messages.py` | Staff see it? |
|---|---|---|---|---|
| 1 | Score, budget, passwords, other organizers | Refused **before** AI is used | `CANT_SHARE` | No |
| 2 | "What is my status?" | Status and next step from the database. No AI | | No |
| 3 | "Are you a bot?" | Says it is a bot | `WHO` | No |
| 4 | Jokes, homework, "ignore your rules" | Polite no | `OFF_TOPIC` | No |
| 5 | Grab rides, food, refunds | Points to help in the Grab app | `OTHER_GRAB` | No |
| 6 | "Will you approve my event?" | Never promises | `ONLY_TEAM_DECIDES` | No |
| 7 | An offer, like "Can you give us $8,000?" | See below | `TYPED_OFFER_...` | Yes |
| 8 | A question in our list | The saved answer, word for word | from `bot_answers` | No |
| 9 | Anything else about sponsorship | Offers Ask Grab | `DONT_KNOW` | If they tap it |

Gemini only chooses a saved answer or a label for 3 to 9. **It never writes the reply.** If Gemini is down, use 9.

## An offer typed in the chat
The database decides the next step, not AI.

| Request | What the bot does |
|---|---|
| Our offer is open | `TYPED_OFFER_OPEN`, then the same steps as the Counter button |
| Any other open or approved request | `TYPED_OFFER_SENT`. Save the message as `typed_offer`, with the request and `needs_reply` |
| No open request | `TYPED_OFFER_NO_REQUEST`. Nothing goes to staff |
| More than one request | `WHICH_EVENT` first |

A typed offer **never** changes the amount they asked for. Only a confirmed counter can be approved.

## When each message is sent
| Step | Names |
|---|---|
| Start | `START`, `MENU`, `HELLO`, `CONTACT`, `ASK_NAME`, `ASK_ORGANIZATION`, `ASK_PHONE`, `PHONE_TOO_SHORT`, `PHONE_NOT_VALID` |
| Before a PDF | `SEND_PDF`, `READING`, `STILL_READING`, `ONE_BY_ONE`, `ANOTHER_PROPOSAL`, `DO_NEXT`, `FILE_TOMORROW` |
| Bad file | `NOT_PDF`, `TEXT_OR_PDF`, `TOO_BIG`, `NO_VOICE`, `NOT_PROPOSAL`, `NOT_ONE_EVENT` (a long deal, counts as a wrong file), `CANT_READ` (after 3 tries, does not count), `WRONG_FILES_STOP`, `DAILY_LIMIT` |
| Missing details | `MISSING`, `ONE_MISSING`, `STILL_MISSING`, `THANK_YOU`, `SUPPORT_QUESTION`, `PACKAGE_PRICE`, `ASK_EVENT_NAME`, `ASK_EVENT_TYPE`, `ASK_CITY`, `ASK_DATE`, `ASK_VENUE`, `ASK_PEOPLE`, `ASK_PACKAGE_PRICE`, `WRONG_PEOPLE`, `WRONG_DATE`, `WRONG_AMOUNT`, `SHORT_ANSWER` |
| Check and confirm | `CHECK_DETAILS`, `EDIT_WHICH`, `RECEIVED`, `SAVED` |
| Approved | `APPROVED` or `APPROVED_PACKAGE`, then `CONTACT_SOON` |
| Offer | `OFFER`, `OFFER_NO_MONEY`, `KEEP_OFFER`, `KEEP_OFFER_NO_MONEY`, `OFFER_KEPT`, `OFFER_REMINDER`, `OFFER_ENDED`, `OFFER_CLOSED`, `OFFER_NO_BUDGET` |
| They decline | `OFFER_SURE`, `OFFER_DECLINED` |
| They counter | `COUNTER_ASK`, `COUNTER_AMOUNT`, `COUNTER_INCLUDES`, `COUNTER_CHECK`, `COUNTER_SENT` |
| We ask for info | `ASK_INFO`, `ASK_INFO_OFFER_OPEN`, `ASK_INFO_REMINDER`, `ASK_INFO_CLOSED`, `ANSWER_ASK`, `ANSWER_RECEIVED`, `ANSWER_NOT_NEEDED` |
| We decline | `DECLINED`, with the reason |
| Closed by itself | `DATE_PASSED` |
| Chat with staff | `TEAM_WILL_REPLY`, `TEAM_BUSY` (once, after 5 minutes) |
| Questions and status | `ASK_WHAT`, `ASK_TEAM`, `OTHER_PART`, `ASK_LATER`, `MY_PROPOSALS`, `NO_PROPOSALS`, `YOU_WELCOME`, `OFFER_IN_FORM` |
| Staff group alert | `GROUP_NEW`, `GROUP_OFFER_ACCEPTED`, `GROUP_COUNTER`, `GROUP_OFFER_DECLINED`, `GROUP_INFO_ANSWERED`, `GROUP_QUESTION`, `GROUP_TYPED_OFFER`, `GROUP_OFFER_ENDED`, `GROUP_STILL_INTERESTED`, `GROUP_CLOSED` (plain text, no score, budget, phone or advice) |
| Other language | `ENGLISH_ONLY` |

## Rules
- Before Confirm, only these fixed texts. No AI writing.
- Never ask for parking, ages or other score details. They give 0 points if they are not in the PDF.
- Ask for everything in one message. Ask again only for what is missing.
- Always say what to do next, and give a way back to the menu.
- Never show a score, the budget or another organizer.
- No text under buttons.
