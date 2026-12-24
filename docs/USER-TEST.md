# User test plan

User tests are 25% of the judges' score. **Owner: AI2.** Everyone helps.

## Who
At least 5 people who did not build it.
- 3 or more event organizers, such as university clubs
- 2 people who act as Grab staff. Real Grab staff is stronger, if possible

| # | Name | Organizer or staff | Date | Done |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

Use first names only, and ask before you record or quote someone. **Give them our made-up PDFs.** Nobody sends a real proposal or a real phone number, because of the free Gemini plan.

## What they do
**Organizer, about 10 minutes**
1. "Here is a proposal PDF. Send it to Grab with this Telegram bot."
2. "Find out what happens next."
3. "Grab offers you less than you asked for. Do what you would really do."

**Staff, about 10 minutes**
1. "Here are 5 requests. Which one do you look at first, and why?"
2. "Decide about this one."
3. "The organizer wants more. What do you do?"

## How
- One person talks, one person writes. Do not help them. If they are stuck for one minute, write it down.
- Measure with a timer.
- At the end, ask: "What was confusing?", "What would stop you from using this?", "How do you do this today?"

## What we measure
| Measure | How | Target | Result |
|---|---|---|---|
| Sends a proposal without help | Count | 4 of 5 | |
| Time to send a proposal | Timer | Under 5 minutes | |
| Details AI reads correctly | `samples/check.py` | 90% | |
| Staff time to decide | Timer, with our portal and with only the PDF | At least half of the manual time saved | |
| Jev agrees with two people who decided first | Made-up PDFs, `samples/README.md` | 8 of 10 | |
| Staff agree with the order of the list | Compare with their own order | Top 2 are the same for most people | |
| Would use it | Yes, maybe or no | 4 of 5 yes | |

Measure the manual time too. Without it, we can't say that we save time.

## After each test
Write the 3 biggest problems on the same day. A problem that 2 people have is fixed first.

## For the judges
Show the real numbers, also the ones that missed the target, and say what you changed because of them. That is stronger than perfect numbers.
