# Event Partner

Helps Grab Cambodia staff review event sponsorship proposals. Organizers use a Telegram bot, staff use a web portal. Techpreneur 2.0 student project, not an official Grab product.

**New here? Open [`START-HERE.md`](START-HERE.md).** It takes 10 minutes.

## Live app
These are safe to share with the team. They are not secrets.

| What | Address |
|---|---|
| Backend health check | https://grab-partnership.onrender.com/health |
| API docs (FastAPI) | https://grab-partnership.onrender.com/docs |
| Supabase URL | `https://fsousnhphnetwcfoykrn.supabase.co` |
| Supabase publishable key | `sb_publishable_TlBmvrs8rvh37hQYUK2H-w_n_wO-In_` |
| Telegram bot | [@event_partner_bot](https://t.me/event_partner_bot). It does not reply yet |
| Kanban board | https://github.com/users/panharithhh/projects/6 |
| Portal | Not online yet (FS2) |

- The free server sleeps, so the first call can take about a minute.
- For the portal, put these in `frontend/.env.local` as `NEXT_PUBLIC_API_URL` (`https://grab-partnership.onrender.com/api/v1`), `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.
- To sign in, see "Test logins" in [`docs/SETUP.md`](docs/SETUP.md).
- Secret keys are never written here. See "Which key goes where" in `docs/SETUP.md`.

## Folders
| Folder | What |
|---|---|
| `backend/` | FastAPI and the Telegram bot |
| `frontend/` | Next.js staff portal |
| `db/` | Database file and its tests |
| `docs/` | All documents, and a guide for each role in `docs/roles/` |
| `.claude/skills/` | Small guides for AI tools |
| `samples/` | Made-up proposals |

## Pages
- [What we discussed and decided](https://claude.ai/artifact/XTCLsRPAY6ge1B1LFCJoLN)
- [Build guide](https://claude.ai/artifact/N2gdQQNAs6kS1DP5sBNkgV)
- [Prototype](https://claude.ai/artifact/LQLLdWGARxuc9hi3GCWt6j)
- [Test scenarios](https://claude.ai/artifact/7RZcsmAgrVv5LaDBbHZyHi)
- [Database plan](https://claude.ai/artifact/H5nSu91NgB6JbHXtPaMdRJ)
- [Design system](https://claude.ai/artifact/7GvYKi4EKvx7AjRNHC8AGG)

These links open for the team only after their owner shares them.
