# Setup

FS1 does steps 1 to 5. FS2 puts the portal online in step 6. Then everyone does step 6 or 7 on their own computer.

## 1. Repo
- Push these files to `main`.
- In GitHub settings, protect `main`: a pull request, one approval and passing checks before merging.

## 2. Supabase (new project)
1. Create a project. Choose a region close to Cambodia, such as Singapore.
2. SQL Editor: run `001_init.sql` **once**, then `002_ai_rules.sql` **once**. Both are in `db/migrations/`. If you already ran 001, run only 002. Then run `check_rls.sql`. The result must be empty.
3. Authentication: turn off public sign-up. Create one user for each staff member.
4. Add those users to `staff`:
   ```sql
   insert into public.staff (user_id, email, display_name, role) values ('<user id>', 'dara@example.com', 'Dara', 'admin');
   ```
5. Copy the project URL, the **publishable** key and the **secret** key.

## 3. Telegram
1. BotFather: use `/revoke` on @event_partner_bot to get a new token, or make a separate bot for testing.
2. Make the staff group, add the bot, and copy the group id. It starts with `-100`.

## 4. Cloudflare R2, Gemini and OpenRouter
- R2: one **private** bucket. Make a key that can only read and write this bucket. Add one lifecycle rule: after 30 days, move to Infrequent Access.
- Gemini: a new key on the free plan. Do not add billing.
- OpenRouter (for Jev): make a key only for this app, set a small spending limit, and turn off providers that train on data in the privacy settings.

## 5. Render
Make a web service from `backend/`.
- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Add every name from `backend/.env.example` with its real value.

Then tell Telegram where the bot is:
```bash
curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  -d "url=https://YOUR-APP.onrender.com/api/v1/webhooks/telegram" \
  -d "secret_token=$TELEGRAM_WEBHOOK_SECRET"
```
Last, follow `db/migrations/cron.sql.example` for the timer.

## 6. Frontend on your computer
```bash
cd frontend
npm ci
cp .env.example .env.local   # then fill it in
npm run dev
```
Open http://localhost:3000 and sign in with a staff account. Open http://localhost:3000/design to see every design part. That page does not need a sign-in.

To put it online: import the repo in Vercel, choose `frontend` as the root folder, and add the three names from `.env.example`. Then set `FRONTEND_URL` in Render to the Vercel address.

## 7. Backend on your computer
```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env         # then fill it in
.venv/bin/pytest             # 29 tests pass
.venv/bin/uvicorn app.main:app --reload
```
Open http://localhost:8000/health. Make the two secrets with `openssl rand -hex 24`.

To check that R2, Supabase, Telegram, Gemini, OpenRouter and Render all work with your keys: `.venv/bin/python -m scripts.check_services`. It is free and never prints a key.

## 8. Test the database on your computer
```bash
cd db/tests && npm ci && npm test    # 92 checks pass
```

## Test logins (temporary)
Each of the 5 team members has two logins. The password is `123456` for all of them.

| Role | Email |
|---|---|
| Admin | Your normal email |
| Reviewer | The same email with `+review` before the @, like `name+review@gmail.com` |

- **For testing only, with made-up proposals.** The backend is online, so anyone who guesses this password can get in.
- **We will revoke it.** Before the user tests start, FS1 changes all 10 passwords and removes this section. Do not write the new ones in Git.

## Which key goes where
| Key | Where |
|---|---|
| Supabase publishable key | `frontend/.env.local` and Vercel. It is safe to be seen |
| Supabase **secret** key, Telegram, R2, Gemini, OpenRouter, `CRON_SECRET` | `backend/.env` and Render. **Never** in `frontend/`, Git or a chat |

## Share keys safely
Use a password manager. Never send keys in Telegram, in an AI chat or in Git.
