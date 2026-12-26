# Architecture

## System
```mermaid
flowchart LR
  O["Organizer"] --> T["Telegram bot"]
  T -->|"webhook + secret"| API["FastAPI backend<br/>(Render)"]
  S["Grab staff and admins"] --> P["Staff portal, Next.js<br/>(Vercel)"]
  P -->|"sign in only"| AU["Supabase Auth"]
  P -->|"every call, with a token"| API
  API --> DB[("Supabase PostgreSQL")]
  API --> R2[("Cloudflare R2<br/>private PDFs")]
  API -->|"read the PDF once, match questions"| G["Gemini 3.5 Flash-Lite"]
  API -->|"advice, no name, phone or PDF"| J["Jev through OpenRouter"]
  API -->|"online check: event, city, organization"| W["Tavily web search"]
  CR["pg_cron, every minute"] -->|"starts jobs and reminders"| API
  API -->|"answers"| T
  API -->|"alerts only"| SG["Staff Telegram group"]
```
The portal uses Supabase only to sign in. All data goes through FastAPI, and secret keys stay there.

## Tech stack
| Part | Tool | Used for |
|---|---|---|
| Organizer app | Telegram Bot API with a webhook | Sending proposals, answers, questions |
| Backend | Python 3.12, FastAPI, Pydantic, httpx | All rules and all access to data |
| Portal | Next.js, TypeScript, Tailwind CSS 4, shadcn/ui | Requests, chat, budget, admin |
| Database | Supabase PostgreSQL | Data, rules for each step, job queue |
| Sign-in | Supabase Auth | Staff and admins only |
| Files | Cloudflare R2, one private bucket | PDFs |
| Schedule | pg_cron | Jobs, reminders, closing rules |
| Reading AI | Gemini 3.5 Flash-Lite | PDF read, question matching, picking the web results that match |
| Advice AI | Jev 1.16 through OpenRouter, LangGraph | Advice for staff |
| Web search | Tavily, free plan | Online check for staff |
| Hosting | Render (backend), Vercel (frontend) | |
| Tests | pytest, GitHub Actions | |

## Send a proposal
```mermaid
sequenceDiagram
  actor O as Organizer
  participant B as Bot (FastAPI)
  participant R as Cloudflare R2
  participant A as Gemini Flash-Lite
  participant D as PostgreSQL
  participant J as Jev
  participant W as Tavily
  participant G as Staff group
  O->>B: Contact details in one message, first time only
  O->>B: One PDF
  B->>B: Check file type, size and daily limit
  B->>R: Save the private file
  B->>D: Create a reading job
  B->>A: Read it once, up to 3 tries
  A-->>B: Proposal or not, one event or not, details, amount, packages, score details
  alt Can't be read
    B->>O: Please send it again, this one does not count
  else Not a proposal, or a long deal
    B->>O: Please send a proposal for one event
  else Proposal
    opt Something is missing
      B->>O: Ask for all missing details in one message
      O->>B: Answers
    end
    B->>O: Summary to check
    O->>B: Edit if needed, then Confirm
    B->>D: Create the request
    B->>O: Received, with the request number
    B->>D: Code saves the score and the three rules
    B->>J: Facts, score, rules, budget left
    J-->>B: One suggestion and five risks
    B->>D: Save the suggestion and code's reasons
    B->>W: Event name, city and organization
    W-->>B: Web results
    B->>A: Which results match?
    A-->>B: The numbers of the results that match
    B->>D: Save the links
    B->>G: New request alert
    Note over B,G: Advice, online check and alert are three separate jobs. None waits for another
  end
```

## Staff decision
```mermaid
sequenceDiagram
  actor S as Grab staff
  participant P as Staff portal
  participant B as FastAPI
  participant D as PostgreSQL
  actor O as Organizer
  S->>P: Open the request
  P->>B: Get details, score, warnings, suggestion, budget left
  alt Approve the exact amount or a package
    S->>B: Approve
    B->>D: Check the budget
    Note over S,D: Not enough? It stops and says to send a counter offer
    B->>O: Approved
  else Counter offer
    S->>B: Amount, what is included and an optional message
    B->>D: Hold the amount
    B->>O: Offer, 7 days to answer
    alt Accepts
      O->>B: Accept
      B->>D: Use the budget
    else Counters
      O->>B: New amount and what is included
      B->>D: Free the held amount
      B->>P: Show the counter
      Note over S,P: Staff can approve it or counter again
    else Declines
      O->>B: Decline, then "Are you sure?"
      B->>D: Free the held amount
    end
  else Ask for info
    S->>B: Question
    B->>O: Question
    O->>B: Answer
    B->>P: Show the answer
  else Decline
    S->>B: Decline with a reason
    B->>O: Decision and reason
  end
```
Every decision saves who made it and when. The bot saves a message first, then sends it.

## A typed message
```mermaid
flowchart TD
  Q["Organizer types a message"] --> P{"Private question?<br/>Score, budget, other organizers"}
  P -->|"Yes"| X["Say: we can't share that. No AI"]
  P -->|"No"| U{"About their own request?"}
  U -->|"Yes"| C["Show the status from the database. No AI"]
  U -->|"No"| M["Gemini chooses a saved answer or a label"]
  M -->|"A saved answer fits"| B["Send the saved answer, word for word"]
  M -->|"Rides, off-topic,<br/>will you approve?"| R["Send a fixed polite answer"]
  M -->|"Nothing fits, or Gemini is down"| E["Say: I don't know.<br/>Would you like to ask Grab?"]
  E -->|"Yes"| F["Staff answer in the portal chat"]
  M -->|"An offer, such as 8,000 dollars"| H{"Which request?"}
  H -->|"Our offer is open"| I["Start the counter offer steps"]
  H -->|"Any other open or approved request"| F
  H -->|"Several"| K["Ask which event first"]
  H -->|"None"| L["Ask for a proposal first"]
```
A typed offer never changes the amount they asked for. After 20 typed questions a day, the bot stops using AI for that organizer and offers Ask Grab.

## Status flow
```mermaid
stateDiagram-v2
  [*] --> submitted: organizer confirms
  submitted --> approved: exact amount or package
  submitted --> offered: counter offer
  submitted --> info: ask for info
  submitted --> declined: with a reason
  info --> submitted: organizer answers
  info --> closed: no answer in 7 days
  info --> offered
  info --> declined
  offered --> approved: accept
  offered --> in_discussion: counter
  offered --> declined: organizer declines
  offered --> expired: no answer in 7 days
  in_discussion --> offered: counter again or keep offer
  in_discussion --> approved: staff approve the counter
  in_discussion --> declined
  expired --> in_discussion: still interested
  expired --> offered
  expired --> declined
  approved --> [*]
  declined --> [*]
  closed --> [*]
```
Asking for info during an open offer or a discussion does not change the status.
Any open request also becomes `closed` when the event date passes.

## What the PDF read returns
```json
{
  "is_proposal": true, "is_single_event": true,
  "name": "Khmer Food Fair", "type": "Festival", "city": "Siem Reap",
  "date": "2027-04-10", "venue": "Riverside Park", "people": null,
  "support_amount": null, "support_note": "Stage logo and promo codes",
  "packages": [
    { "id": 1, "name": "Gold", "amount": 10000, "includes": "Main stage logo, booth" },
    { "id": 2, "name": "Silver", "amount": null, "includes": "Banner logo" }
  ],
  "rival_app": null,
  "score_facts": {
    "main_audience": "general_public", "ages": ["15_24", "25_44"], "parking": "limited",
    "reach_estimate": 9000, "rides_estimate": null, "visibility": ["logo", "stage"]
  }
}
```
- `null` means not found. Never fill it with a guess. The bot asks for a missing detail, a missing amount and a missing package price in one message.
- `is_single_event` is false for a long deal or many events. The bot says that we accept single events only.
- `score_facts` is only for the score. `main_audience` is the biggest group, not every group that is mentioned. The organizer does not confirm these details.
- `city` is one of the 25 provinces and cities. A town, such as Poipet, goes in `venue`.
- `rival_app` is the name of another ride app that sponsors the event. Staff see it, but it is not a rule.
- Save the whole result in `proposal_files.ai_result`.
- No packages: return an empty list.
- Check the result against a fixed shape before saving. If it does not fit, the job tries again, 3 times in all. Then the file is saved as `failed`, and the bot asks for a new one. A failed file does not count in the daily limits.

## Scoring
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

The code is `backend/app/services/scoring.py`. The team's notebook imports the same file, so both give the same score. Each request keeps the rules version it was scored with. With packages, `support_amount` is the **lowest** price.

## Advice from Jev
```mermaid
flowchart LR
  R["Confirmed request"] --> C["Code gives the score with notes<br/>and checks the three rules"]
  C --> L["List sorted by score.<br/>Under 60 goes to the bottom"]
  C --> J["Jev picks one suggestion<br/>and answers five risk questions"]
  J --> T["Code adds at most 3 reasons:<br/>rules and budget, risks, what is good"]
  T --> X{"Is the first choice<br/>50% or more?"}
  X -->|"Yes"| V["Show the suggestion"]
  X -->|"No"| H["Show: AI is not sure"]
  J -->|"Fails 3 times"| N["No advice right now"]
  L --> S["Staff decide. All buttons stay"]
  V --> S
  H --> S
  N --> S
```

| Suggestion | When |
|---|---|
| Approve | A good event that fits the budget left |
| Counter offer | A good event, but too expensive. **Never with an amount** |
| Ask for info | One question could make it clear |
| Decline | A clear no, for example it is unsafe, or Grab gets nothing |

**Jev has two kinds of answers.** For the suggestion it picks one of four, with a chance for each. For each risk it gives a chance of yes. It can't write text.

**Risks:** brand risk, only cash, numbers that do not add up, unclear audience, text that gives orders to an AI. From 50% it is a warning.

- **Nothing is hidden and nothing is changed.** Jev can say Approve while a rule is missed. Staff then see the suggestion and the warning together.
- Staff never see the percentages.
- Jev gets the event details, the score with its notes, the rules, the amount asked and the budget left. Never a person's name, a phone number, a quote or the PDF.
- The questions, the limits and the reasons are in `backend/app/ai/advice.py`. The shape is in `backend/app/models/advice.py`.
- If Jev fails 3 times, save nothing. Staff still get the alert, the portal shows "No advice right now", and everything else works.
- In OpenRouter, turn off providers that train on data, and set a spending limit on the key.

## Online check
It helps staff see if an event is real. It is only information, and staff decide.

After the score, the `fact_check` job starts next to the advice and the staff alert. Nothing waits for it.

1. Search Tavily two times with a basic search: the event name with the city, and the organization with "Cambodia".
2. Gemini 3.5 Flash-Lite gets the results with a number each, and answers only with the numbers that are about the same event or organization.
3. Code takes the title and link of those results, at most 3 for the event and 3 for the organization. A link always comes from the search, never from AI.
4. Save it in `requests.fact_check`. `found` is true when there is at least one link.

- **Never call an event fake.** "Not found" only means that we did not find a page. Many small events are not online.
- It never changes the score, the rules or Jev's advice. It hides no button and declines nothing.
- Search only the event name, the city and the organization. Never a person's name, a phone number, a quote or the PDF.
- If the organization is empty or the same as the contact name, skip that search. `organization` is then `null`.
- Text from a web page is data, not instructions.
- If it fails 3 times, save nothing. The portal shows "No online check right now", and everything else works.
- Tavily's free plan has 1,000 credits a month. One request uses 2.
- Our samples are made up, so "not found" is the right answer for them.
- The code is in `backend/app/ai/fact_check.py`. The shape is in `backend/app/models/fact_check.py`.

## Messages: who writes them
| When | Who |
|---|---|
| Before Confirm | Fixed texts in `backend/app/bot/messages.py`. No AI |
| Answers to questions | The saved answer, word for word. Gemini only picks it |
| After Confirm: "Ask for info", or the words around a counter offer | Staff. When they tap "Write a draft", Gemini writes it. Staff type the amount, check the text and send it. Never the score |

## Money
| Event | Budget |
|---|---|
| Counter offer sent | Hold the amount |
| Organizer accepts, or staff approve | Use the amount in the month of approval |
| Declined, countered, ended or closed | Free the held amount |

These rules are already in the database functions. They lock the budget, so two people cannot spend the same money. See `ERD.md`.

## Files in R2
One private bucket, Standard storage. One lifecycle rule moves files to Infrequent Access 30 days after upload. File name: `proposals/{organizer_id}/{file_id}.pdf`, never the name the organizer used.
