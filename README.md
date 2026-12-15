# KorGram Telegram Bot

Telegram bot for KorGram partner applications and TikTok view-payout information.

## Features
- Partner application flow (name, TikTok username, profile link, country, contact)
- Admin notification for new applications
- Partner cabinet with application status
- Payout terms and minimum view threshold
- Support contact
- Admin commands to update displayed terms

## Local setup
1. Use Python 3.11 or newer.
2. Install dependencies: `pip install -r requirements.txt`
3. Set `BOT_TOKEN`, `ADMIN_ID`, and `DATABASE_URL` in your environment.
4. Start: `python bot.py`

Never commit credentials or share your Telegram bot token in chat.

## Environment variables
- `BOT_TOKEN` — required Telegram bot token.
- `ADMIN_ID` — administrator Telegram numeric ID.
- `DATABASE_URL` — PostgreSQL connection string.

## Admin commands
- `/admin` — show admin command help
- `/setminviews 400` — set minimum view threshold
- `/setrate <text>` — set the payout rate description
- `/setpayout <text>` — set payout procedure
- `/setsupport <text>` — set support contact
- `/applications` — show the latest applications

The initial minimum view threshold is 400. No payout amount is assumed; set the actual terms with `/setrate`.

## Deployment
The included `render.yaml` defines a Render background worker and PostgreSQL database. Set the Telegram token as a secret environment variable during the initial Blueprint setup or in the Render Dashboard.