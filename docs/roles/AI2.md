# AI2, advice

**You own:** advice from Jev, its warnings, the online check, and the user test plan.

**You give:** FS2 the advice on the request page. The team the test results.

**You need:** AI1 the PDF result. An OpenRouter key with a spending limit. A free Tavily key.

**Your folders:** `backend/app/ai/advice.py`, `backend/app/models/advice.py`, `backend/app/ai/fact_check.py`, `backend/app/models/fact_check.py`, `docs/USER-TEST.md`. To change another folder, ask its owner.

Do the tasks in order. Ask the AI for a plan before it writes code.

## Stage 1: one full path, by Sunday 27 December

### 1.1 User test plan
```
Read AGENTS.md first. Read docs/USER-TEST.md. Help me finish the plan for check-in 2: who the 5 or more testers are, the date for each, the tasks, and what we measure. Keep it to one page.
```
| | |
|---|---|
| Files | `docs/USER-TEST.md` |
| Test | read it aloud to the team |
| Done when | 5 or more people have a date |
| Waiting for someone? | Nobody. **Needed on Monday** |

### 1.2 Make the notebook use the app's code
Copy the prompt from `docs/NOTEBOOK-FIX.md`.
| | |
|---|---|
| Files | the notebook, saved in `samples/` without its output |
| Test | 4.27 |
| Done when | Night Run scores 75 in the notebook and in the app |
| Waiting for someone? | Nobody |

## Stage 2: offers and questions, by Friday 1 January

### 2.1 Ask Jev
```
Read AGENTS.md first. Read "Advice from Jev" in docs/ARCHITECTURE.md and all of backend/app/ai/advice.py. QUESTIONS, read_answers and build_advice are ready, do not change their rules. Build ask_jev with httpx: POST https://openrouter.ai/api/v1/decisions with model, state, questions and provider {"data_collection": "deny"}. Bring the retries from our notebook. The state has only the event details, the score with its notes, the rule results, the amount asked and the budget left. Never a person's name, a phone number, a quote or the PDF. Then add LangGraph for the steps: ask, read_answers, build_advice, save in requests.advice. If it fails 3 times, save nothing, but the staff alert must still go out. Add tests with a fake reply.
```
| | |
|---|---|
| Files | `ai/advice.py`, `requirements.txt` |
| Test | 4.21 to 4.26, 4.29 to 4.31, 10.19, 10.20 |
| Done when | The request page shows a real suggestion with at most 3 reasons, and nothing is hidden |
| Waiting for someone? | Use a fixed reply, like the one in `test_read_jev` |

### 2.2 Is Jev right and steady?
```
Read AGENTS.md first. Read "Is Jev right?" in samples/README.md. Run Jev two times on every sample. Show a table: the suggestion each time, what our two people agreed, and the risks. Count how many are the same as the people, and how many are the same both times. Do not change any number to make it look better.
```
| | |
|---|---|
| Files | the notebook, `samples/runs/` |
| Test | about 20 samples |
| Done when | The result is in `docs/DECISIONS.md` and `docs/USER-TEST.md`. Target: 8 of 10 |
| Waiting for someone? | AI1 2.2 |

## Stage 3: waiting rules and fixes, by Tuesday 5 January

### 3.1 Results for the pitch
```
Read AGENTS.md first. Here are the notes from the user tests. Make a short summary: the numbers next to each target, 3 things that worked, 3 things we changed, and 2 short quotes. Do not change or invent any number.
```
| | |
|---|---|
| Files | `docs/USER-TEST.md` |
| Test | compare with the raw notes |
| Done when | Ready for check-in 3 |
| Waiting for someone? | User tests |

### 3.2 "Write a draft" for staff (only if there is time)
```
Read AGENTS.md first. Build ai/draft_message.py and POST /requests/{id}/draft with FS1. It runs only when staff tap "Write a draft". Gemini writes one short, polite text: a question for Ask for info, or the words around a counter offer. Never an amount, the score, a rule or a promise. If the text has one of these, throw it away and show "Please write it yourself". Staff see it in the box, change it and send it. It is never sent by itself.
```
| | |
|---|---|
| Files | `ai/draft_message.py`, one endpoint with FS1 |
| Test | 4.25, 4.32 |
| Done when | Staff can change the draft |
| Waiting for someone? | Skip if time is short |

### 3.3 Online check
```
Read AGENTS.md first. Read "Online check" in docs/ARCHITECTURE.md and the fact_check sample in docs/API.md. Build models/fact_check.py with the shape FactCheck, and ai/fact_check.py with run_fact_check(*, request, save). Use httpx for Tavily (POST https://api.tavily.com/search, basic search) and Gemini 3.5 Flash-Lite as in ai/draft_message.py. No new library. Gemini answers only with the numbers of the results that match, and code takes the links from the search. Search only the event name, city and organization. If it fails 3 times, return None and save nothing. Never call an event fake. Add tests with fake replies: found, not found, a number that does not exist, no key, a failed search, the organization is the same as the contact name, and a web page that gives orders to the AI.
```
| | |
|---|---|
| Files | `ai/fact_check.py`, `models/fact_check.py` |
| Test | the new tests, and about 10 searches with names of public events |
| Done when | A public event gives the right links, and a made-up sample gives "not found" |
| Waiting for someone? | FS1 3.4 for the setting `tavily_api_key`. Until then, test with fake replies |
