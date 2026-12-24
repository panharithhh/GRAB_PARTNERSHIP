import os

os.environ.update(
    TELEGRAM_BOT_TOKEN="test", TELEGRAM_WEBHOOK_SECRET="test-webhook-secret", CRON_SECRET="test-cron-secret-1",
    SUPABASE_URL="http://localhost", SUPABASE_SECRET_KEY="test",
)
