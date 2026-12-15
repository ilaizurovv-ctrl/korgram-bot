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
3. Copy `.env.example` to `.env` and set `BOT_TOKEN`.
4. Export environment variables (or use a local dotenv runner).
5. Start: `python bot.py`

Never commit `.env` or share your Telegram bot token in chat.

## Environment variables
- `BOT_TOKEN` — required Telegram bot token.
- `ADMIN_ID` — administrator Telegram numeric ID (defaults to the configured KorGram admin).
- `DB_PATH` — SQLite database file path (defaults to `korgram.db`).

## Admin commands
- `/admin` — show admin command help
- `/setminviews 400` — set minimum view threshold
- `/setrate <text>` — set the payout rate description
- `/setpayout <text>` — set payout procedure
- `/setsupport <text>` — set support contact
- `/applications` — show the latest applications

The initial minimum view threshold is 400. No payout amount is assumed; set the actual terms with `/setrate`.

## Important deployment note
The bot uses SQLite. On a cloud host, configure persistent storage for the database file before using it with real partner data. Without persistent storage, application records and settings may be lost during redeploys or instance replacement.
