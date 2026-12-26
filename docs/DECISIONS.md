# Decisions

The newest is at the top. When something changes, add a new line. Do not edit old lines; write "replaces D-xx".

| ID | Date | Decision | Why |
|---|---|---|---|
| D-62 | 26 Dec 2026 | Online check: after Confirm, a job searches the web for the event and the organization with Tavily (free plan, no card). Gemini picks the results that match. Staff see links, or "We couldn't find this online". It is only information: it never changes the score, hides a button or declines a request | Nothing in the app checked if a proposal is real. Google Search through Gemini needs billing, and we use the free plan |
| D-61 | 26 Dec 2026 | No minimum number of people, and no 50% count. Three rules stay, only as warnings: 4 weeks, any of the 25 provinces and cities, a type on our list. Staff still see the number of people. Replaces D-49 | One number does not fit every event: a good conference can have fewer than 500 people. Nobody can check the 50% before the event |
| D-60 | 26 Dec 2026 | The made-up test PDFs and their answers are saved in Git, in `samples/`. Real events are not | Everyone tests with the same files |
| D-59 | 25 Dec 2026 | Portal forms use `react-hook-form`, `zod` and Next.js Server Actions, as written in `frontend/AGENTS.md` | FS2's choice for the portal |
| D-58 | 25 Dec 2026 | An admin cannot turn off or demote their own account | So there is always at least one admin |
| D-57 | 25 Dec 2026 | Testing: a model that is free on Vercel AI Gateway first (`VERCEL_AI`). If not, the free Gemini key for Gemini, and OpenRouter for Jev, Gemma and other small models. The deployed app uses only the Gemini key and OpenRouter. Completes D-23 and D-39 | The lowest cost while we test |
| D-56 | 24 Dec 2026 | Test: made-up PDFs only. Two people decide each PDF before they see Jev's answer. Targets: 90% of details correct, and Jev agrees with them on 8 of 10 | Without this we can't say that the AI is good |
| D-55 | 24 Dec 2026 | AI writes a draft only when staff tap "Write a draft", for Ask for info or a counter offer. Staff type the amount. Completes D-42 | No calls for a decision that staff don't choose |
| D-54 | 24 Dec 2026 | Single events only. A long deal gets a polite no. A PDF that can't be read 3 times does not count in the limits | One simple flow. Fair to the organizer |
| D-53 | 24 Dec 2026 | At most 3 reasons: rules and budget first, then risks from 50%, then what is good. No percentages. Under 50% staff see "AI is not sure" | The most important comes first |
| D-52 | 24 Dec 2026 | Jev picks one of four suggestions and answers five risk questions. Nothing is hidden, also with a missed rule, over the budget or with a brand risk. Replaces D-40 | Staff see everything and decide |
| D-51 | 24 Dec 2026 | Approving over the budget left stays stopped. The button stays and says "Not enough budget. Send a counter offer." | Money can't be spent twice |
| D-50 | 24 Dec 2026 | Another ride app as a sponsor is not a rule any more. Staff only see its name. The event type is the new rule | Staff judge it themselves |
| D-49 | 24 Dec 2026 | Four rules, only as warnings: 4 weeks, 500 people after counting 50%, any of the 25 provinces and cities, a type on our list. Replaces the rules in D-44, the weights stay | Grab can expect to reach at most half of the people |
| D-48 | 24 Dec 2026 | The score uses the main audience, ages, parking, reach and ride estimates, and what Grab gets. A detail that is not in the PDF gives 0. Replaces D-41 | The old points gave almost every event 54 to 87. An event with 80 people got 60 |
| D-47 | 24 Dec 2026 | If time is short, leave out first: AI draft question, then dashboard, staff page and archive, then reminders, then advice | The main flow must always work |
| D-46 | 24 Dec 2026 | GitHub Projects is the board. FS1 puts the backend online, FS2 the portal, AI2 leads user tests | One owner for each job |
| D-45 | 24 Dec 2026 | 20 typed questions a day per organizer. After that no AI, the bot offers Ask Grab | Protects the free Gemini plan |
| D-44 | 24 Dec 2026 | Score weights: audience 30, mobility 25, value 20, brand 25. Must pass: 4 weeks, 500 people, service area, no rival ride app | The same rules for every request. A missed rule never declines it |
| D-43 | 24 Dec 2026 | English only | One language to write and test |
| D-42 | 24 Dec 2026 | Before Confirm, the bot sends fixed texts only. After Confirm, AI can write a draft, and staff check and send it | AI must not promise something Grab did not agree to |
| D-41 | 24 Dec 2026 | The score uses the starting points from the prototype, in the test and in the app | Both must give the same score. Check again after the 20-PDF test |
| D-40 | 24 Dec 2026 | Jev can suggest approve, counter offer, ask for info or decline, never an amount. Code hides a suggestion that breaks a rule | Staff always decide |
| D-39 | 24 Dec 2026 | Jev gives the advice, through OpenRouter. LangGraph runs the steps. Replaces Gemini 3.8 Flash in D-05 | Jev gives choices, not text, so it cannot invent reasons |
| D-38 | 24 Dec 2026 | Telegram updates and finished jobs are deleted after 30 days. Requests are kept | Keeps the free database small |
| D-37 | 24 Dec 2026 | Each request keeps a copy of the contact details | Old requests stay correct |
| D-36 | 24 Dec 2026 | A package with no price: the bot asks for it before Confirm | AI never guesses |
| D-35 | 24 Dec 2026 | A new Supabase project and one clean `001_init.sql` | No old data to move, no old keys |
| D-34 | 24 Dec 2026 | The bot refuses rides, off-topic, private questions and "will you approve?" with fixed texts | Staff are not disturbed, and the bot never promises |
| D-33 | 24 Dec 2026 | An offer typed in the chat goes to the request and the chat by itself | Nobody has to tap Ask Grab |
| D-32 | 24 Dec 2026 | Portal uses Tailwind and shadcn/ui, with a light and dark theme, on every screen size | Ready parts are faster, and AI tools know them well |
| D-31 | 24 Dec 2026 | Portal design rules live in `frontend/AGENTS.md`. Main colour is `#4FAE5A` with white text | Every page looks the same, whoever builds it |
| D-30 | 24 Dec 2026 | Staff can approve the organizer’s counter. The organizer confirms the amount first | Nobody has to accept twice |
| D-29 | 24 Dec 2026 | The staff portal lives in `frontend/`, and the bot has its own folder | Clear pair with `backend/`. Fewer people change the same files |
| D-28 | 24 Dec 2026 | Budget rules live in database functions | Two people can never spend the same money |
| D-27 | 24 Dec 2026 | New repo and new database, built only from the final flow | Old code and tables had removed ideas |
| D-26 | 24 Dec 2026 | Portal reads data only through FastAPI. Tables are closed with RLS | One place to protect |
| D-25 | 24 Dec 2026 | No short PDF links and no `initData` check | Backend checks sign-in. No Mini App |
| D-24 | 23 Dec 2026 | Leaving in the middle keeps the proposal | Found while testing the prototype |
| D-23 | 23 Dec 2026 | Free Gemini plan, made-up proposals only | Google can use free plan content |
| D-22 | 23 Dec 2026 | Two storage classes, moved automatically after 30 days | Cheaper for old files |
| D-21 | 23 Dec 2026 | Money counts in the month of approval | Budget is monthly |
| D-20 | 23 Dec 2026 | One person can approve any amount | Fast and simple |
| D-19 | 23 Dec 2026 | Stuck requests get reminders or close by themselves | Nothing waits forever |
| D-18 | 23 Dec 2026 | The 7 days of an offer start at delivery | Fair to the organizer |
| D-17 | 23 Dec 2026 | A sent offer can't be changed | Organizers can trust Grab's word |
| D-16 | 23 Dec 2026 | Approve is never editable. Any change is a counter offer | No confusion |
| D-15 | 23 Dec 2026 | Staff choose a package inside Approve | Proposals often have Gold, Silver, Bronze |
| D-14 | 23 Dec 2026 | Support without money is allowed | Some events need only promo codes |
| D-13 | 23 Dec 2026 | Only the organizer corrects the amount | Staff never change the request |
| D-12 | 23 Dec 2026 | Staff decline needs a reason. Organizer decline does not | |
| D-11 | 23 Dec 2026 | Low scores go to the bottom, never declined automatically | Good events are not lost |
| D-10 | 23 Dec 2026 | Each decision shows who made it. No "Handled by" | Less to build |
| D-09 | 23 Dec 2026 | Questions: Gemini chooses from saved answers, or offers to ask Grab | No made-up answers |
| D-08 | 23 Dec 2026 | Proposal check is yes or no, in the same AI read | No extra cost |
| D-07 | 23 Dec 2026 | 3 proposals a day. Stop after 3 wrong files | Lower AI cost |
| D-06 | 23 Dec 2026 | Contact and missing details are asked in one message | Fewer messages |
| D-05 | 23 Dec 2026 | Gemini 3.5 Flash-Lite reads, 3.8 Flash advises | |
| D-04 | Dec 2026 | Chat history is in the portal. The Telegram group is alerts only | |
| D-03 | Dec 2026 | English only | |
| D-02 | Dec 2026 | No free kit | |
| D-01 | Dec 2026 | Agreements are handled by Grab outside this system | |

## Open
| Question | Owner | Until then |
|---|---|---|
| Are Jev's answers steady? Run about 20 PDFs twice | AI2 | Show the advice, staff decide |
| Are the starting points good? Compare the order with two people | FS1, AI2 | Use the points in `backend/app/services/scoring.py` |
| The final logo | Team | Use `frontend/public/logo.svg` |
| Who leads the board, the user tests and the pitch? | Team | Suggestions are in `TASKS.md` |
