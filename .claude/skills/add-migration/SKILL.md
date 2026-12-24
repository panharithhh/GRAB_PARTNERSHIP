---
name: add-migration
description: Use when adding or changing a database table, column, index or status in Event Partner.
---
1. Read `docs/ERD.md` and `db/migrations/001_init.sql`. Check for the same column under another name.
2. Create the next numbered file in the migrations folder. Never edit an old one.
3. Use `if not exists` for new tables and columns.
4. For a new table, add `alter table <name> enable row level security;` and `revoke all on <name> from anon, authenticated;`. For a new function, add `revoke execute ... from public, anon, authenticated;`. Do not add policies.
5. Never drop a column or table in the same change that stops using it.
6. Update `docs/ERD.md` and add a line to `docs/DECISIONS.md` if a rule changed.
7. Add a check in `db/tests/flow.mjs` and run `npm test` there.
8. Show the SQL to the person. Do not run it on the shared database yourself.
