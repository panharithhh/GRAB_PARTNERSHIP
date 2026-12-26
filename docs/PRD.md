# Product requirements

Event Partner helps Grab Cambodia review event sponsorship proposals. Organizers use a Telegram bot, staff use a web portal. It is a student project for Techpreneur 2.0, not an official Grab product. If this file and `DECISIONS.md` disagree, the newest line in `DECISIONS.md` is right.

## Problem
Only 10 to 20% of proposals get reviewed (Grab team estimate). Good events are sometimes missed entirely.

## Goal
Every proposal is read, scored and visible, so staff can review the strongest events first and every organizer gets an answer.

## Users
| User | Where | Needs |
|---|---|---|
| Organizer | Telegram | Send one PDF, know the status, get a clear answer |
| Grab staff | Web portal | See the best events first, decide quickly, stay in budget |
| Admin | Web portal | Change scoring, budget, bot answers and staff access |

## Main flow
1. The organizer sends name, organization and phone **in one message** (first time only).
2. They send one PDF. AI reads it once, and checks that it is a proposal for one event.
3. The bot asks for **all missing details in one message**. If some are still missing, it asks only for those.
4. The organizer checks the summary, edits mistakes and confirms.
5. Code gives the score and checks three rules. Jev picks one suggestion. The online check looks for the event and the organization. The staff group gets an alert, and it waits for neither.
6. Staff approve, send a counter offer, ask for info or decline.
7. The organizer gets the answer in the same chat. Grab handles the agreement outside this system.

## Requirements

### Organizer
| ID | Requirement |
|---|---|
| O1 | PDF only, up to 20 MB, up to 3 proposals a day |
| O2 | A file that is not a proposal gets a clear no and does not count. Stop after 3 wrong files in a day |
| O2b | Single events only. A long partnership deal gets a polite no, and counts as a wrong file |
| O2c | If a PDF can't be read after 3 tries, the bot asks for a new file. It does not count in the limits |
| O3 | Required: name, type, city, date, venue, people, support amount, and a price for each package |
| O4 | Support without money is allowed. Save the amount as 0 and what they need |
| O5 | The organizer can correct every detail, the amount and package prices before Confirm |
| O6 | Leaving in the middle never loses the proposal. "Continue my proposal" returns to the same step |
| O7 | My proposals shows the status and next step, never the score |
| O8 | Typed questions get the saved answer that fits. If none fits, offer to ask Grab. 12 answers to start, up to 20 typed questions a day |
| O8b | A counter needs an amount and what is included. The bot asks for what is missing and shows a summary to confirm |
| O8c | An offer typed in the chat: starts the counter steps when our offer is open, goes to staff for any other open or approved request, or asks for a proposal first. With several requests, the bot asks which one |
| O8d | Rides, off-topic, private questions and "will you approve?" get a fixed polite answer |
| O9 | Declining an offer needs one "Are you sure?" and no reason |
| O10 | English only |

### Staff
| ID | Requirement |
|---|---|
| S1 | List sorted by score. Under 60 is marked "Low score" at the bottom, never declined automatically |
| S2 | Approve the exact amount, or choose one package. The amount cannot be edited |
| S2b | When the organizer counters, staff can approve that counter in one click. The organizer does not need to accept again |
| S3 | A package over the budget left is visible but cannot be chosen. Approving over the budget left is stopped: "Not enough budget. Send a counter offer." |
| S4 | Counter offer for anything different. If it equals the request, a package or their counter, tell staff to use Approve |
| S5 | A sent offer cannot be changed until the organizer answers or it ends. Ask for info is still possible |
| S6 | Decline needs a reason, and the organizer sees it |
| S7 | Every decision shows who made it and when |
| S8 | Chat history is saved in the portal. The Telegram group gets alerts only |
| S8b | The request page shows Jev's suggestion with at most 3 short reasons, never an amount and never a percentage. First missed rules and budget, then risks, then what is good |
| S8c | Nothing is hidden. The suggestion and all buttons stay, also with a missed rule, a risk or a low score |
| S8d | If Jev's first choice is under 50%, staff see "AI is not sure" |
| S8e | "Write a draft" writes the words for Ask for info or a counter offer. Staff type the amount, check the text and send it |
| S8f | The request page shows the online check: links that were found, or "We couldn't find this online. This doesn't mean it's fake." It hides nothing and never changes the score |
| S9 | Staff can open the PDF at any time while signed in |
| S9b | After a staff reply, the organizer's messages go straight to staff for 24 hours |
| S10 | The portal works in light and dark, on a phone, tablet and computer |

### Admin
| ID | Requirement |
|---|---|
| A1 | Change score weights (total 100), the three rules, budget and settings |
| A2 | Add, edit and remove bot answers. See questions the bot could not answer |
| A3 | Invite staff, change roles, turn off access |
| A4 | Dashboard with what is waiting |

### Score
Code gives the score, never AI. Each part gets 0 to 5 points, and then its weight.

| Part | Weight | Points |
|---|---|---|
| Audience fit | 30 | The average of two numbers. **Main audience:** university students 5, high school students 4, working professionals, community groups or general public 3, business owners or other 2, families 1. **Ages:** only 15 to 24 gives 5, with one more group 4, with several 2, without them 1 |
| Mobility demand | 25 | Parking: easy 0, limited 3, hard or none 5. Hard parking means more people need a ride |
| Measurable value | 20 | A reach estimate gives 2, a ride estimate gives 2, and 1 more if there is at least one |
| Brand visibility | 25 | Booth 2, stage 1, logo 1, pickup point 1 |

A detail that is not in the PDF gives **0**. The bot does not ask for it, and staff see "Not in the proposal".

**Example the whole team checks: 75.** Night Run: mostly working professionals, ages 15 to 45 and over, limited parking, reach 9,000, rides 900, and booth, stage, logo and pickup point. 15 + 15 + 20 + 25.

**Three rules, only as warnings:**
1. At least 4 weeks before the event
2. Any of the 25 provinces and cities in Cambodia. Only an event outside Cambodia gets a warning
3. An event type on the list: festival, concert, sports, university, conference, exhibition, market or community. Admins can change the list

The number of people is not a rule. Staff see it, and it does not change the score.

Another ride app as a sponsor is not a rule. Staff see its name, and it does not change the score.

### Budget
| ID | Requirement |
|---|---|
| B1 | One monthly budget, $25,000 to start. An approval counts in the month it was approved |
| B2 | A counter offer holds its amount. It is free again when the offer is declined, countered or ends |
| B3 | Nobody can approve or offer more than the budget left. One person can approve any amount inside it |

### AI
| ID | Requirement |
|---|---|
| AI1 | Gemini reads each PDF once. A detail it does not find stays empty, never a guess |
| AI2 | Gemini picks the saved answer that fits. The bot sends it word for word |
| AI3 | Jev picks one: approve, counter offer, ask for info or decline. A good event that costs too much is a counter offer. It also checks five risks, and 50% or more becomes a warning. It writes no text. Staff always decide |
| AI4 | Jev never gets a person's name, a phone number, a quote or the PDF |
| AI5 | If Jev fails 3 times, staff still get the alert. The portal shows "No advice right now" and everything else works |
| AI6 | On the free Gemini plan, use made-up proposals only |
| AI7 | After Confirm, the online check searches for the event and the organization. If it fails 3 times, the portal shows "No online check right now" and everything else works |

### Requests that wait too long
| Case | What happens |
|---|---|
| Nobody reviews | Staff group reminder after 3 working days, or 7 days for a low score |
| Staff do not answer a counter | Staff group reminder after 3 working days |
| No answer to Ask for info | Remind once after 2 days, close after 7 |
| No answer to an offer | One reminder, ends after 7 days, counted from delivery |
| Event date passes | Close it, tell the organizer, free the money |

## Not in this version
Message not delivered, cancel or change after sending, phone change, cancelling an approved event, two people sending the same event, the same file twice, Khmer, voice messages, long partnership deals.

## How we know it works
The test scenarios pass on the real bot and portal (link in `README.md`), and the numbers in `USER-TEST.md` reach their targets.

## Dates
| When | What |
|---|---|
| Mon 28 Dec, 20:00 | Check-in 2: live build and a user-test plan with at least 5 people |
| Wed 6 Jan, 20:00 | Check-in 3: feature freeze, only fixes after this |
| Fri 8 Jan, 18:00 | Everything handed in |
| Sat 9 Jan | Demo Day: 7-minute pitch, 5-minute questions |
