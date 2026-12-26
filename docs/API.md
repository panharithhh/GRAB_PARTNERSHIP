# API

The agreement between backend, portal and bot. Every path starts with `/api/v1`. **Draft: FS1, FS2 and FS3 agree on it before building.**

Portal calls send `Authorization: Bearer <Supabase token>`. The server checks the token, then finds the person in `staff`.

**Already working:** approve, approve a counter, counter offer, keep the offer, ask for info, decline, the Telegram webhook secret and the timer secret. **Still to build:** everything that starts with `GET`, chat and admin.

## Staff
| Call | Body | Notes |
|---|---|---|
| `GET /me` | | Name and role |
| `GET /requests?status=&q=&sort=` | | Low scores last |
| `GET /requests/{id}` | | Details, score, advice, online check, offer, history, budget left |
| `GET /requests/{id}/file` | | Returns the PDF after the staff check |
| `POST /requests/{id}/approve` | `{ "package_id": 2 }` or `{}` | The `id` from `packages` in the request. **Never send an amount** |
| `POST /requests/{id}/approve-counter` | `{ "offer_id": "..." }` | Approves the counter on the last offer. **Never send an amount** |
| `POST /requests/{id}/offers` | `{ "amount": 4000, "includes": "..." }` | Counter offer, in whole dollars. 0 is allowed with `includes`. Is there a message too? Send the offer first, then the message with `POST /conversations/.../messages` |
| `POST /requests/{id}/offers/keep` | | Sends the last offer again |
| `POST /requests/{id}/ask` | `{ "question": "..." }` | |
| `POST /requests/{id}/draft` | `{ "for": "info" }` or `"counter"` | Later. Gemini writes the words, `{ "text": "..." }`. Nothing is sent |
| `POST /requests/{id}/decline` | `{ "reason": "..." }` | Reason is required |
| `GET /conversations` | | Waiting first |
| `GET /conversations/{organizer_id}/messages` | | |
| `POST /conversations/{organizer_id}/messages` | `{ "body": "...", "reply_to": 12 }` | |
| `GET /budget`, `GET /scoring` | | Everyone on the team can see these |

`GET /scoring` answers with `version`, `audience_fit`, `mobility_demand`, `measurable_value`, `brand_visibility`, `min_weeks`, `cities`, `event_types` and `low_score_below`.

## Admin only
| Call | Notes |
|---|---|
| `PUT /admin/scoring` | Weights must add up to 100. Also `min_weeks`, `cities` and `event_types`. Creates a new rules version |
| `PUT /admin/settings` | Budget, limits, days |
| `GET, POST, PUT, DELETE /admin/bot-answers` | |
| `GET /admin/bot-questions` | Questions without an answer |
| `GET, POST, PATCH /admin/staff` | Invite, change role, turn off |
| `GET /admin/dashboard` | |

Admin bodies use the database column names. `PUT` needs every field.

| Call | Body |
|---|---|
| `PUT /admin/scoring` | `audience_fit`, `mobility_demand`, `measurable_value`, `brand_visibility`, `min_weeks`, `cities`, `event_types` |
| `PUT /admin/settings` | `monthly_budget`, `max_proposals_per_day`, `max_wrong_files_per_day`, `offer_days`, `quiet_hours`, `contact_days`, `group_alerts` |
| `POST /admin/bot-answers`, `PUT /admin/bot-answers/{id}` | `question`, `answer`, `other_words`, `show_as_button`, `position`. The same question twice gives 409 `already_exists` |
| `PATCH /admin/staff/{user_id}` | `role` or `disabled`. An admin cannot turn off or demote themselves (409 `move_not_allowed`) |

## Machines
| Call | Protected by |
|---|---|
| `POST /webhooks/telegram` | `X-Telegram-Bot-Api-Secret-Token` |
| `POST /internal/run-jobs` | `X-Cron-Secret` |

## Errors
```json
{ "detail": "over_budget" }
```
| Code | When |
|---|---|
| 401 | Not signed in |
| 403 | Not staff, access is off, or not an admin |
| 404 | `not_found` |
| 409 | A rule said no: `already_changed`, `over_budget`, `choose_a_package`, `use_approve`, `offer_closed`, `no_counter`, `reason_missing`, `move_not_allowed` |
| 422 | Wrong or extra fields |
| 429 | Too many calls |

## Sample answers
FS2 can build every page with these before the backend is ready. FS1 must return the same names.

`GET /requests`
```json
{
  "counts": { "submitted": 1, "info": 0, "offered": 0, "in_discussion": 0, "expired": 0, "approved": 0, "declined": 0, "closed": 0 },
  "items": [{
    "id": "7c1e0000-0000-0000-0000-000000000001", "code": "R1001", "name": "Coast Music Festival", "organizer": "Coast Live Events",
    "date": "2027-04-10", "people": 5000, "asked": 5000, "hasPackages": true,
    "status": "submitted", "score": 82, "note": "Waiting 1 day for review", "missesRule": false
  }]
}
```

`GET /requests/{id}`
```json
{
  "id": "7c1e0000-0000-0000-0000-000000000001", "code": "R1001", "status": "submitted", "name": "Coast Music Festival",
  "type": "Festival", "city": "Sihanoukville", "venue": "Independence Beach", "date": "2027-04-10", "people": 5000,
  "asked": 5000, "note": "Stage logo and promo codes",
  "packages": [
    { "id": 11, "name": "Gold", "amount": 10000, "includes": "Main stage logo and booth" },
    { "id": 12, "name": "Silver", "amount": 5000, "includes": "Banner logo" }
  ],
  "rival_app": null,
  "score": 82,
  "score_parts": { "audience_fit": 27, "mobility_demand": 15, "measurable_value": 20, "brand_visibility": 20 },
  "score_notes": {
    "audience_fit": "Main audience: university students. Ages: 15 to 24, 25 to 44",
    "mobility_demand": "Parking: limited",
    "measurable_value": "Reach: 20,000. Rides: 1,800",
    "brand_visibility": "Grab gets: booth, stage, logo"
  },
  "weights": { "audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25 },
  "rule_checks": [
    { "rule": "notice", "ok": true, "text": "Notice: 56 days (needs 28)" },
    { "rule": "city", "ok": true, "text": "City: Sihanoukville" },
    { "rule": "event_type", "ok": true, "text": "Event type: Festival" }
  ],
  "advice": { "suggestion": "approve", "sure": true, "reasons": ["The audience is a good fit", "It gives reach and ride estimates", "Grab is easy to see at the event"] },
  "fact_check": {
    "event": { "found": true, "links": [{ "title": "Coast Music Festival 2027", "url": "https://example.com/coast-music-festival" }] },
    "organization": { "found": false, "links": [] },
    "checked_at": "2027-02-13T09:01:00+07:00"
  },
  "offer": null,
  "organizer_said": null,
  "organizer": { "id": "2a000000-0000-0000-0000-000000000001", "name": "Nary Sim", "org": "Coast Live Events", "phone": "010 555 063" },
  "agreed": null,
  "budget_left": 17400,
  "history": [{ "at": "2027-02-13T09:00:00+07:00", "text": "Request submitted", "by": null }]
}
```
- `offer`: `{ "id": "...", "amount": 4000, "includes": "...", "status": "open", "ends_at": "...", "counter_amount": null, "counter_includes": null }`
- `organizer_said`: `{ "kind": "typed_offer", "text": "Can you give us $8,000?" }` or `counter_offer`
- `agreed`: `{ "amount": 5000, "includes": "Silver: Banner logo", "by": "Dara", "at": "..." }`
- `advice` is `null` when Jev did not answer. When `sure` is false, show "AI is not sure". A reason that starts with "Warning:" is red
- `fact_check` is `null` when there is no result: show "No online check right now". When `found` is false, show "We couldn't find this online. This doesn't mean it's fake." `organization` is `null` when it was not searched: leave that line out
- `score_notes` come from `score_notes()` in `services/scoring.py`. `rival_app` comes from the AI read

`GET /conversations`
```json
[{ "organizer_id": "2a000000-0000-0000-0000-000000000001", "name": "Nary Sim", "org": "Coast Live Events", "waiting": true, "last": "Can we add a booth?", "at": "2027-02-14T10:02:00+07:00" }]
```

`GET /conversations/{organizer_id}/messages`
```json
[{ "id": 5, "sender": "organizer", "who": "Nary", "kind": "message", "body": "Can we add a booth?", "needs_reply": true, "delivery": "sent", "at": "2027-02-14T10:02:00+07:00" }]
```

`GET /budget`
```json
{ "month": "February 2027", "total": 25000, "agreed": 4600, "held": 3000, "left": 17400 }
```

`GET /me`
```json
{ "name": "Dara", "role": "admin" }
```

