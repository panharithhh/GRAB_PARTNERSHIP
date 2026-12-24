---
name: check-before-merge
description: Use before opening or merging a pull request in Event Partner.
---
1. Run `cd backend && .venv/bin/pytest`. All tests must pass. If `frontend/` changed, also run `cd frontend && npm run lint && npm run build`. If `db/` changed, also run `cd db/tests && npm test`.
2. Run `gitleaks git .`. It must find nothing.
3. Read the diff. Look for: secrets, `NEXT_PUBLIC_` with a secret, SQL built with an f-string, a new table without RLS, a portal endpoint without the staff check, an amount sent by the portal in Approve, a name or phone number sent to Jev, a colour code outside `globals.css`.
4. Check that none of the removed ideas in `AGENTS.md` came back.
5. Run the test scenarios for the part that changed.
6. Report what you ran and the real result. If something was not tested, say so.
