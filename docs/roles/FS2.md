# FS2, portal

**You own:** every portal page, in light and dark, on every screen size.

**You give:** a portal that works for the demo.

**You need:** FS1 the endpoints. Until then, use the sample answers in `docs/API.md`.

**Your folders:** `frontend/`. To change another folder, ask its owner.

Do the tasks in order. Ask the AI for a plan before it writes code.

## Stage 1: one full path, by Sunday 27 December

### 1.1 Run it and put it online
```
Read AGENTS.md first. Read docs/SETUP.md step 6 and frontend/AGENTS.md. Help me run the frontend, open /design, and put it online with Vercel. Never ask me to paste a key in this chat.
```
| | |
|---|---|
| Files | none, only settings |
| Test | `/design` shows every part in light and dark. Sign-in works |
| Done when | The team can open the Vercel address |
| Waiting for someone? | Without the keys from FS1, `/design` still works |

### 1.2 Requests page
```
Read AGENTS.md first. Read frontend/AGENTS.md. Build the Requests page with the parts in components/, to match the prototype. Add search, sort and status tabs. Use the sample answer of GET /requests in docs/API.md behind one switch, so I can change to the real API later. Add loading, empty and error. Then go through the check list in frontend/AGENTS.md.
```
| | |
|---|---|
| Files | `app/(staff)/requests/page.tsx` |
| Test | 4.2, 9.1 to 9.3 |
| Done when | It looks like the prototype at 390px and 1440px, in light and dark |
| Waiting for someone? | Use the sample answer |

### 1.3 Request page
```
Read AGENTS.md first. Read frontend/AGENTS.md. Build the request page: RequestTicket, NextStep, Facts, RequestColumns, the three rules, score details with score_notes, Advice, the other ride app if there is one, organizer and history. Use the sample answer of GET /requests/{id}. Show only the buttons each status allows, as in docs/PRD.md and the prototype.
```
| | |
|---|---|
| Files | `app/(staff)/requests/[id]/page.tsx` |
| Test | 4.1, 4.3, 4.20 to 4.22, 9.7 |
| Done when | Every part of the prototype page is there |
| Waiting for someone? | Use the sample answer |

### 1.4 Approve
```
Read AGENTS.md first. Add Approve to the request page. With packages, use PackageChoice and send package_id. Without packages, send nothing. Never send an amount. Show clear messages for over_budget and already_changed.
```
| | |
|---|---|
| Files | request page |
| Test | 4.4 to 4.6, 4.15, 10.9 |
| Done when | A real request can be approved, and the organizer gets the message |
| Waiting for someone? | FS1 1.3. Approve itself already works |

## Stage 2: offers and questions, by Friday 1 January

### 2.1 Counter offer, ask and decline
```
Read AGENTS.md first. Add Counter offer with a preview before sending, Ask for info, Decline with ready reasons, Keep our offer, and Approve their counter. The functions are in lib/api.ts. If the server says use_approve, tell staff to use Approve.
```
| | |
|---|---|
| Files | request page |
| Test | 4.7 to 4.14, 5.3 to 5.4, 5.12 to 5.20 |
| Done when | Every button in the prototype works |
| Waiting for someone? | Nobody. These endpoints already work |

### 2.2 Chat
```
Read AGENTS.md first. Build the Chat page. On a laptop, the list and the conversation are side by side. On a phone, show the list, then one conversation with a back button. Waiting chats come first. Check for new messages every few seconds.
```
| | |
|---|---|
| Files | `app/(staff)/chat/page.tsx` |
| Test | 7.7 to 7.17, 7.24 |
| Done when | Staff can answer a question |
| Waiting for someone? | FS1 2.1, use the sample answers |

### 2.3 Budget and scoring
```
Read AGENTS.md first. Build the Budget and Scoring pages. Only an admin sees the controls.
```
| | |
|---|---|
| Files | `budget/`, `scoring/` |
| Test | 9.4, 9.5 |
| Done when | The numbers match the backend |
| Waiting for someone? | FS1 2.2 |

## Stage 3: waiting rules and fixes, by Tuesday 5 January

### 3.1 Admin pages
```
Read AGENTS.md first. Build the admin pages in this order: Scoring, Settings, Bot answers, Staff, Dashboard. Hide the Admin area for reviewers. The backend also checks it.
```
| | |
|---|---|
| Files | `app/(staff)/admin/` |
| Test | 8.1 to 8.16, 9.6 |
| Done when | An admin can change a rule and a bot answer |
| Waiting for someone? | Skip Staff and Dashboard if time is short |

### 3.2 Every screen, both themes
```
Read AGENTS.md first. Open every page at 320, 390, 768, 1024 and 1440px, in light and dark. List every problem, then fix them one by one. Do not change the design.
```
| | |
|---|---|
| Files | `frontend/` |
| Test | 9.8, 10.17, 10.21 |
| Done when | No sideways scrolling, and all text is easy to read |
| Waiting for someone? | Nobody |

### 3.3 Online check box
```
Read AGENTS.md first. Read frontend/AGENTS.md and the fact_check sample in docs/API.md. Under "AI advice" on the request page, add a box "Online check" with one line for the event and one for the organization. Found: show the links by their title. Not found: "We couldn't find this online. This doesn't mean it's fake." No result: "No online check right now". Show titles as plain text. Open only http and https links, in a new tab with rel="noopener noreferrer". Use these texts exactly, and never hide or turn off a button. Show the box in app/design/ too.
```
| | |
|---|---|
| Files | `components/`, request page, `app/design/` |
| Test | found, not found, organization is null, and no result, at 390px and 1440px, in light and dark |
| Done when | All four look right, and every button still works |
| Waiting for someone? | FS1 3.4. Until then, use the sample answer |
