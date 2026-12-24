# Fix the test notebook

The notebook still tests the old app. AI1 does steps 1 to 3, AI2 does steps 4 to 8. After this, the notebook and the app give the same result, because the notebook imports the app's code.

Copy this into your AI tool, with the notebook open:

```
Read AGENTS.md first. Then read docs/ARCHITECTURE.md ("What the PDF read returns", "Scoring", "Advice from Jev"), backend/app/models/proposal.py, backend/app/services/scoring.py and backend/app/ai/advice.py. The app is right and the notebook is old. Change only the notebook. Show me a plan first.

1. Paths: use this repo's backend folder, found from the notebook's own place, not a path on one computer. Remove every import from the old repo: app.ai.extract, app.services.proposals, app.ai.decision. Remove LOAD_RULES_FROM_DB and everything that reads SUPABASE_SERVICE_ROLE_KEY.
2. PDF read: ask for the ProposalRead shape and check it with ProposalRead. It includes is_proposal, is_single_event, support_amount, packages, rival_app and score_facts. Not found is null or an empty list, never a guess. main_audience is the biggest group. Try 3 times, and print the reason when it fails.
3. After the read, stop with a clear stage: "can't be read", "not a proposal", "not one event", or "missing details". Required: name, type, city, date, venue, people, support amount, and a price for every package. A date in the past is a missing detail. Never ask for a score detail such as parking.
4. Score: delete official_score and score_why. Import points, weighted, score, score_notes and rule_checks from app.services.scoring. Use the defaults in db/migrations/001_init.sql and 002_ai_rules.sql: weights 30, 25, 20, 25, 4 weeks, 500 people, reach_percent 50, the 25 provinces and cities, and the list of event types. Night Run must score 75.
5. Budget: 25,000 a month. Compare it with the amount asked, or the lowest package price. Delete the ride cost estimate.
6. Jev: import QUESTIONS, read_answers and build_advice from app.ai.advice. It picks approve, counter, info or decline. A good event that is too expensive is a counter. Add "data_collection": "deny" to provider. Send only the event details, score, notes, rule results, amount asked and budget left. Never quotes, a person's name, a phone number or the PDF.
7. Delete guardrails, blocked outcomes, staff_choice and ADMIN_ALLOW_APPROVE_BELOW_LINE. Nothing is hidden. A missed rule, over the budget, a risk from 50% and a low score are warnings. Show at most 3 reasons. Under 50% show "AI is not sure".
8. The message writer: do not run it in the batch. Make one function that I call by hand, like the button "Write a draft". For a counter offer it writes no amount, because staff type it. Keep the check for forbidden words.

Then change the results part:
- Read samples/expected. Show how many details are correct for each field, and list the wrong ones.
- Read samples/expected/decisions.csv. Show how often Jev agrees with what our two people agreed. Never show Jev's answer before that file is filled.
- Run Jev two times on each PDF and show where the answer changed.
- Fill ORGANIZER_ANSWERS for the PDFs with missing details, so every PDF reaches the score.
- Save results only in samples/runs/. Clear the output of the notebook before a commit.

Remove Chip Mong, SSEAYP and YFE. Use only made-up proposals. Do not change the app's code to make the notebook pass. At the end, list what you changed and what does not work yet.
```

## Done when
- [ ] Night Run scores **75** in the notebook and in the app
- [ ] A 12-month deal stops with "not one event"
- [ ] An expensive good event gets a counter offer
- [ ] An event with beer and students shows a warning, and Jev's suggestion is still there
- [ ] An event with 900 people misses the people rule, because Grab counts 450
- [ ] Kampot and Mondulkiri pass the city rule
- [ ] No quote, name or phone number goes to Jev
- [ ] The two numbers for the judges are there: details correct, and Jev agrees with people
