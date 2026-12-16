import logging
import os
import hmac
import base64
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from iris_features import init_iris_db, register_iris_handlers

from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ConversationHandler, MessageHandler,
    ContextTypes, filters,
)
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "8717928428"))
DATABASE_URL = os.environ["DATABASE_URL"]
WEBHOOK_URL = os.getenv("WEBHOOK_URL", f"https://{os.environ['RENDER_EXTERNAL_HOSTNAME']}").rstrip("/")
WEBHOOK_SECRET = base64.urlsafe_b64encode(os.environ["WEBHOOK_SECRET"].encode()).decode().rstrip("=")

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("korgram")

MENU = ReplyKeyboardMarkup(
    [
        ["🤝 Стать партнёром"],
        ["💸 Выплаты за просмотры", "👤 Мой кабинет"],
        ["🆘 Поддержка"],
    ],
    resize_keyboard=True,
)
NAME, TIKTOK, PROFILE, COUNTRY, CONTACT = range(5)


def db():
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    with closing(db()) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id BIGINT PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                joined_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL,
                full_name TEXT NOT NULL,
                tiktok_username TEXT NOT NULL,
                profile_url TEXT NOT NULL,
                country TEXT NOT NULL,
                contact TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'На рассмотрении',
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute(
            "INSERT INTO settings(key, value) VALUES('min_views', '400') "
            "ON CONFLICT(key) DO NOTHING"
        )
        conn.commit()


def setting(key, default=""):
    with closing(db()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=%s", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(%s, %s) "
            "ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",
            (key, str(value)),
        )
        conn.commit()

async def reply(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup=None):
    chat_id = update.effective_chat.id
    banner_id = setting("banner_file_id", "")
    if banner_id:
        await context.bot.send_photo(chat_id=chat_id, photo=banner_id)
    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)


async def set_banner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text(
            "⛔ Этот аккаунт не указан как администратор KorGram. "
            "Отправьте баннер с аккаунта администратора."
        )
        return

    photo_id = None
    if update.message.photo:
        photo_id = update.message.photo[-1].file_id
    elif update.message.document and (update.message.document.mime_type or "").startswith("image/"):
        photo_id = update.message.document.file_id

    if not photo_id:
        await update.message.reply_text("Пришлите изображение как фото или файл-картинку.")
        return

    set_setting("banner_file_id", photo_id)
    await update.message.reply_text(
        "✅ Баннер сохранён! Теперь он будет отправляться перед сообщениями бота."
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO users(telegram_id, username, first_name, joined_at) "
            "VALUES(%s, %s, %s, %s) ON CONFLICT(telegram_id) DO UPDATE SET "
            "username=excluded.username, first_name=excluded.first_name",
            (user.id, user.username or "", user.first_name or "",
             datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
    await reply(update, context, 
        "Добро пожаловать в KorGram! 👋\n\n"
        "Здесь можно подать заявку на партнёрство и узнать условия выплат "
        "за просмотры TikTok. Выберите нужный раздел в меню.",
        reply_markup=MENU,
    )


async def rates(update: Update, context: ContextTypes.DEFAULT_TYPE):
    min_views = setting("min_views", "400")
    rate_text = setting("rate_text", "")
    if not rate_text:
        rate_text = (
            "💎 KORGRAM — ТАРИФЫ ВЫПЛАТ 💎\n\n"
            "🔥 Зарабатывай на просмотрах TikTok вместе с KorGram!\n\n"
            "💰 ТВОИ ВЫПЛАТЫ:\n\n"
            "🌟 400 просмотров — 600 ⭐\n"
            "🌟 800 просмотров — 1 200 ⭐\n"
            "🌟 1 200 просмотров — 1 800 ⭐\n"
            "🌟 1 600 просмотров — 2 400 ⭐\n"
            "🌟 2 000 просмотров — 3 000 ⭐\n"
            "🌟 2 400 просмотров — 3 600 ⭐\n"
            "🌟 2 800 просмотров — 4 200 ⭐\n"
            "🌟 3 000 просмотров — 4 500 ⭐\n\n"
            "🚀 Чем больше просмотров — тем больше вознаграждение!\n\n"
            "💎 Становись партнёром KorGram и зарабатывай вместе с нами!\n\n"
            "🤝 KORGRAM — ТВОИ ПРОСМОТРЫ, ТВОЯ НАГРАДА!"
        )
    # Convert escaped line breaks in older saved settings to real newlines.
    rate_text = rate_text.replace("\\n", "\n").replace("\\r", "\r")
    payout_text = setting("payout_text", "")
    payout_text = payout_text.replace("\\n", "\n").replace("\\r", "\r")
    text = (
        "💸 Условия выплат KorGram\n\n"
        f"Минимальный порог просмотров: {min_views}.\n\n"
        f"{rate_text}"
    )
    if payout_text:
        text += f"\n\nПорядок выплат: {payout_text}"
    text += "\n\nПросмотры и выплаты подтверждаются после проверки статистики."
    await reply(update, context, text, reply_markup=MENU)


async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT id, tiktok_username, status, created_at FROM applications "
            "WHERE telegram_id=%s ORDER BY id DESC", (uid,)
        ).fetchall()
    if not rows:
        await reply(update, context, 
            "В вашем кабинете пока нет заявок. Нажмите «Стать партнёром», "
            "чтобы отправить первую заявку.",
            reply_markup=MENU,
        )
        return
    lines = ["👤 Ваш кабинет", ""]
    for row in rows:
        lines.append(
            f"Заявка №{row['id']} · @{row['tiktok_username']}\n"
            f"Статус: {row['status']}\nДата: {row['created_at'][:10]}"
        )
    await reply(update, context, "\n\n".join(lines), reply_markup=MENU)


async def support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = setting("support_contact", "https://t.me/korhoul")
    await reply(update, context, f"🆘 Поддержка KorGram\n\n{contact}", reply_markup=MENU)


async def join_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, context, "🤝 Заявка на партнёрство KorGram\n\nКак вас зовут?")
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["full_name"] = update.message.text.strip()
    await reply(update, context, "Укажите ваш TikTok username (без ссылки).")
    return TIKTOK


async def get_tiktok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["tiktok_username"] = update.message.text.strip().lstrip("@")
    await reply(update, context, "Пришлите ссылку на ваш профиль TikTok.")
    return PROFILE


async def get_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["profile_url"] = update.message.text.strip()
    await reply(update, context, "В какой стране вы находитесь?")
    return COUNTRY


async def get_country(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["country"] = update.message.text.strip()
    await reply(update, context, "Оставьте контакт для связи (Telegram username или другой способ).")
    return CONTACT


async def get_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    data = context.user_data
    values = (
        user.id, data["full_name"], data["tiktok_username"],
        data["profile_url"], data["country"], update.message.text.strip(),
        datetime.now(timezone.utc).isoformat(),
    )
    with closing(db()) as conn:
        cur = conn.execute(
            "INSERT INTO applications(telegram_id, full_name, tiktok_username, "
            "profile_url, country, contact, created_at) VALUES(%s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            values,
        )
        app_id = cur.fetchone()["id"]
        conn.commit()
    await reply(update, context, 
        f"✅ Заявка №{app_id} отправлена! Администратор рассмотрит её и свяжется с вами.",
        reply_markup=MENU,
    )
    admin_text = (
        f"🆕 Новая заявка KorGram №{app_id}\n"
        f"Имя: {data['full_name']}\nTikTok: @{data['tiktok_username']}\n"
        f"Профиль: {data['profile_url']}\nСтрана: {data['country']}\n"
        f"Контакт: {values[5]}\nTelegram ID: {user.id}"
    )
    decision_buttons = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Одобрить", callback_data=f"app:approve:{app_id}"),
         InlineKeyboardButton("❌ Отклонить", callback_data=f"app:reject:{app_id}")]
    ])
    try:
        banner_id = setting("banner_file_id", "")
        if banner_id:
            await context.bot.send_photo(chat_id=ADMIN_ID, photo=banner_id)
        await context.bot.send_message(
            chat_id=ADMIN_ID, text=admin_text, reply_markup=decision_buttons
        )
    except Exception:
        log.exception("Could not notify admin about application %s", app_id)
    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await reply(update, context, "Подача заявки отменена.", reply_markup=MENU)
    return ConversationHandler.END


def is_admin(update: Update):
    return update.effective_user and update.effective_user.id == ADMIN_ID


async def admin_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    await reply(update, context, 
        "Команды администратора:\n"
        "/setminviews 400 — минимальный порог просмотров\n"
        "/setrate Текст тарифа — описание ставки\n"
        "/setpayout Текст — порядок выплат\n"
        "/setsupport Контакт — контакт поддержки\n"
        "/applications — последние заявки"
    )


async def setminviews(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    if len(context.args) != 1 or not context.args[0].isdigit():
        await reply(update, context, "Формат: /setminviews 400")
        return
    set_setting("min_views", context.args[0])
    await reply(update, context, f"Минимальный порог установлен: {context.args[0]} просмотров.")


async def set_text_setting(update: Update, context: ContextTypes.DEFAULT_TYPE, key: str, label: str):
    if not is_admin(update):
        return
    value = " ".join(context.args).strip()
    if not value:
        await reply(update, context, f"Формат: /{key} ваш текст")
        return
    setting_key = {"rate_text": "rate_text", "payout_text": "payout_text",
                   "support_contact": "support_contact"}[key]
    set_setting(setting_key, value)
    await reply(update, context, f"{label} обновлено.")


async def setrate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_text_setting(update, context, "rate_text", "Описание тарифа")


async def setpayout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_text_setting(update, context, "payout_text", "Порядок выплат")


async def setsupport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_text_setting(update, context, "support_contact", "Контакт поддержки")


async def application_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update):
        await query.answer("Нет доступа.", show_alert=True)
        return

    try:
        _, action, raw_id = query.data.split(":", 2)
        app_id = int(raw_id)
    except (ValueError, AttributeError):
        await query.answer("Некорректная заявка.", show_alert=True)
        return

    new_status = "Одобрена" if action == "approve" else "Отклонена"
    if action not in ("approve", "reject"):
        await query.answer("Неизвестное действие.", show_alert=True)
        return

    with closing(db()) as conn:
        row = conn.execute(
            "UPDATE applications SET status=%s WHERE id=%s AND status='На рассмотрении' "
            "RETURNING telegram_id, tiktok_username",
            (new_status, app_id),
        ).fetchone()
        conn.commit()

    if not row:
        await query.answer("Заявка уже обработана или не найдена.", show_alert=True)
        return

    await query.answer("Решение сохранено.")
    await query.edit_message_reply_markup(reply_markup=None)
    await query.message.reply_text(f"Заявка №{app_id}: {new_status.lower()}.")
    user_text = (
        f"🎉 Ваша заявка KorGram №{app_id} одобрена! Добро пожаловать в партнёры."
        if action == "approve" else
        f"К сожалению, ваша заявка KorGram №{app_id} отклонена. По вопросам обратитесь в поддержку: "
        f"{setting('support_contact', 'https://t.me/korhoul')}"
    )
    try:
        await context.bot.send_message(chat_id=row["telegram_id"], text=user_text)
    except Exception:
        log.exception("Could not notify applicant %s about application %s", row["telegram_id"], app_id)


async def applications(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT id, full_name, tiktok_username, status FROM applications "
            "ORDER BY id DESC LIMIT 10"
        ).fetchall()
    if not rows:
        await reply(update, context, "Заявок пока нет.")
        return
    text = "\n\n".join(
        f"№{r['id']} · {r['full_name']} · @{r['tiktok_username']}\n{r['status']}"
        for r in rows
    )
    await reply(update, context, "Последние заявки:\n\n" + text)


async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "🤝 Стать партнёром":
        return await join_start(update, context)
    if text == "💸 Выплаты за просмотры":
        return await rates(update, context)
    if text == "👤 Мой кабинет":
        return await profile(update, context)
    if text == "🆘 Поддержка":
        return await support(update, context)


telegram_app = (
    Application.builder()
    .token(BOT_TOKEN)
    .base_url("http://48.102.32.24:8081/bot")
    .base_file_url("http://48.102.32.24:8081/file/bot")
    .build()
)
conversation = ConversationHandler(
    entry_points=[
        CommandHandler("join", join_start),
        MessageHandler(filters.Regex("^🤝 Стать партнёром$"), join_start),
    ],
    states={
        NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
        TIKTOK: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_tiktok)],
        PROFILE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_profile)],
        COUNTRY: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_country)],
        CONTACT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_contact)],
    },
    fallbacks=[CommandHandler("cancel", cancel)],
)
telegram_app.add_handler(CommandHandler("start", start))
telegram_app.add_handler(CommandHandler("rates", rates))
telegram_app.add_handler(CommandHandler("profile", profile))
telegram_app.add_handler(CommandHandler("support", support))
telegram_app.add_handler(CommandHandler("admin", admin_help))
telegram_app.add_handler(CommandHandler("setminviews", setminviews))
telegram_app.add_handler(CommandHandler("setrate", setrate))
telegram_app.add_handler(CommandHandler("setpayout", setpayout))
telegram_app.add_handler(CommandHandler("setsupport", setsupport))
telegram_app.add_handler(CommandHandler("applications", applications))
telegram_app.add_handler(CallbackQueryHandler(application_decision, pattern=r"^app:(approve|reject):\d+$"))
telegram_app.add_handler(MessageHandler(filters.PHOTO, set_banner))
telegram_app.add_handler(conversation)
telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_router))
register_iris_handlers(telegram_app)


@asynccontextmanager
async def lifespan(api: FastAPI):
    init_db()
    init_iris_db()
    await telegram_app.initialize()
    await telegram_app.start()
    await telegram_app.bot.set_webhook(
        url=f"{WEBHOOK_URL}/telegram",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=Update.ALL_TYPES,
    )
    log.info("KorGram webhook bot started")
    try:
        yield
    finally:
        await telegram_app.stop()
        await telegram_app.shutdown()


api = FastAPI(lifespan=lifespan)


@api.get("/")
async def home():
    return {"service": "KorGram Telegram bot", "status": "ok"}


@api.get("/healthz")
async def healthz():
    return {"status": "ok"}


@api.post("/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token, WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    payload = await request.json()
    update = Update.de_json(payload, telegram_app.bot)
    await telegram_app.process_update(update)
    return JSONResponse({"ok": True})
