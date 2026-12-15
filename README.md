# KorGram Telegram Bot

Telegram bot for KorGram partner applications and TikTok view-payout information.

## Features
- Partner application flow (name, TikTok username, profile link, country, contact)
- Admin notification for new applications
- Partner cabinet with application status
- Payout terms and minimum view threshold
- Support contact
- Admin commands to update displayed terms
- Telegram webhook mode for a free web-service deployment

## Local setup
1. Use Python 3.11 or newer.
2. Install dependencies: `pip install -r requirements.txt`
3. Set `BOT_TOKEN`, `ADMIN_ID`, `DATABASE_URL`, and `WEBHOOK_SECRET`.
4. Set `WEBHOOK_URL` to your public HTTPS URL.
5. Start: `uvicorn bot:api --host 0.0.0.0 --port 8000`

Never commit credentials or share your Telegram bot token in chat.

## Environment variables
- `BOT_TOKEN` — required Telegram bot token.
- `ADMIN_ID` — administrator Telegram numeric ID.
- `DATABASE_URL` — PostgreSQL connection string (Neon Free can be used).
- `WEBHOOK_SECRET` — random secret used to authenticate Telegram webhook requests.
- `WEBHOOK_URL` — public HTTPS URL; on Render it is derived from `RENDER_EXTERNAL_HOSTNAME`.

## Admin commands
- `/admin` — show admin command help
- `/setminviews 400` — set minimum view threshold
- `/setrate <text>` — set the payout rate description
- `/setpayout <text>` — set payout procedure
- `/setsupport <text>` — set support contact
- `/applications` — show the latest applications

The initial minimum view threshold is 400. No payout amount is assumed; set the actual terms with `/setrate`.

## Free deployment
The included `render.yaml` describes a free Render web service. It uses Telegram webhooks because Render does not offer free background workers. The free web service sleeps after 15 minutes without inbound traffic and may take about one minute to wake. Use an external PostgreSQL provider such as Neon's Free plan for persistent application data. Free plans have usage and reliability limits; this setup is for a small test project, not guaranteed 24/7 production hosting.