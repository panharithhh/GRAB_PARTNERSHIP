# It does not work

Look here first. If you fix something new, add it.

| Problem | Try this |
|---|---|
| **The bot does not answer** | Open `/health` on Render. If it is slow, the free server was asleep, so wait a minute. Then check the webhook: `https://api.telegram.org/bot<token>/getWebhookInfo`, in your own browser only |
| The webhook says 403 | `TELEGRAM_WEBHOOK_SECRET` in Render must be the same as `secret_token` in `setWebhook` |
| The bot answers two times | Two servers use the same bot. Use a separate test bot on your computer |
| **"Reading your proposal…" and nothing more** | Look at `processing_jobs`: is the job `failed`? Read `error`. Is the timer in Supabase running? |
| Jobs stay `waiting` | The timer is off, or `CRON_SECRET` is different. See `db/migrations/cron.sql.example` |
| Gemini says 429 | The free limit is reached. Wait, or use fewer test files |
| No advice on the request | Is `OPENROUTER_API_KEY` set, and is there money left on the key? The rest works without advice |
| The score looks too low | Open Score details. "Not in the proposal" gives 0 points. This is correct |
| `column "reach_percent" does not exist` | `002_ai_rules.sql` was not run |
| **The portal says 401** | Sign in again. Check that the frontend and backend use the **same** Supabase project |
| The portal says 403 | The person is not in `staff`, or `disabled_at` is filled |
| A CORS error in the browser | `FRONTEND_URL` in Render must be exactly the Vercel address, with no `/` at the end |
| 409 `already_changed` | Someone decided first. Refresh the page. This is correct |
| 409 `over_budget` | Correct. Less money is left than this costs. The portal says "Not enough budget. Send a counter offer." |
| 409 `use_approve` | Correct. The offer is the same as the request, a package or their counter |
| `permission denied for table` | You used the publishable key. Only the backend reads tables |
| `rows_are_only_added`, `request_is_confirmed` | The database protects this on purpose. Do not turn the trigger off |
| `next build` fails | Run `npm ci` again. Check the three names in `.env.local` |
| Dark mode looks wrong | A page uses a colour like `bg-white`. Use the classes in `frontend/AGENTS.md` |
| `npx shadcn add` wants to replace a file | Say no for `button`, `input`, `select` and `globals.css` |
| **A key was pushed to GitHub** | Tell the team now. Turn the key off first, then make a new one. Deleting the commit is not enough |
| The AI builds an old idea | Say: "Read AGENTS.md again, the part about removed ideas" |
| Two people changed the same file | The owner of the folder decides which version stays |

## Ask for help like this
```
Task: FS3 1.3
I did: ...
I expected: ...
I got: ... (copy the error, remove any key)
I already tried: ...
```
