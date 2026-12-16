import re
import time
from datetime import timedelta

from telegram import ChatPermissions, Update
from telegram.ext import CommandHandler, MessageHandler, ContextTypes, filters


COOLDOWN_SECONDS = 60


def _db():
    from bot import db
    return db()


def _args(update, context):
    message = update.effective_message
    if message and message.text and message.text.startswith("!"):
        parts = message.text[1:].split()
        return parts[1:]
    return context.args or []


def init_iris_db():
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS iris_members (
                chat_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                first_name TEXT NOT NULL DEFAULT '',
                xp BIGINT NOT NULL DEFAULT 0,
                coins BIGINT NOT NULL DEFAULT 0,
                warns INTEGER NOT NULL DEFAULT 0,
                reputation INTEGER NOT NULL DEFAULT 0,
                last_activity DOUBLE PRECISION NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS iris_chat_settings (
                chat_id BIGINT PRIMARY KEY,
                welcome_text TEXT NOT NULL DEFAULT 'Добро пожаловать, {name}! 👋'
            )
        """)
        conn.commit()


def _touch_member(conn, chat_id, user):
    conn.execute(
        """
        INSERT INTO iris_members(chat_id, user_id, username, first_name)
        VALUES(%s, %s, %s, %s)
        ON CONFLICT(chat_id, user_id) DO UPDATE SET
          username=EXCLUDED.username, first_name=EXCLUDED.first_name
        """,
        (chat_id, user.id, user.username or "", user.first_name or "Участник"),
    )


async def track_activity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not message or not user or user.is_bot or chat.type not in ("group", "supergroup"):
        return
    now = time.time()
    with db() as conn:
        _touch_member(conn, chat.id, user)
        row = conn.execute(
            "SELECT last_activity FROM iris_members WHERE chat_id=%s AND user_id=%s",
            (chat.id, user.id),
        ).fetchone()
        if not row or now - row["last_activity"] >= COOLDOWN_SECONDS:
            conn.execute(
                """
                UPDATE iris_members SET xp=xp+1, coins=coins+1, last_activity=%s
                WHERE chat_id=%s AND user_id=%s
                """,
                (now, chat.id, user.id),
            )
        conn.commit()


async def welcome_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message or not message.new_chat_members:
        return
    with db() as conn:
        row = conn.execute(
            "SELECT welcome_text FROM iris_chat_settings WHERE chat_id=%s",
            (message.chat_id,),
        ).fetchone()
    template = row["welcome_text"] if row else "Добро пожаловать, {name}! 👋"
    for member in message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await message.reply_text(template.replace("{name}", member.mention_html()), parse_mode="HTML")
        except Exception:
            await message.reply_text(f"Добро пожаловать, {member.first_name}! 👋")


async def set_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type not in ("group", "supergroup"):
        return
    if not await _is_chat_admin(update, context):
        await update.effective_message.reply_text("⛔ Команда доступна администраторам чата.")
        return
    value = " ".join(_args(update, context)).strip()
    if not value:
        await update.effective_message.reply_text("Использование: /setwelcome Текст. Можно использовать {name}.")
        return
    with db() as conn:
        conn.execute(
            """
            INSERT INTO iris_chat_settings(chat_id, welcome_text) VALUES(%s, %s)
            ON CONFLICT(chat_id) DO UPDATE SET welcome_text=EXCLUDED.welcome_text
            """,
            (update.effective_chat.id, value[:800]),
        )
        conn.commit()
    await update.effective_message.reply_text("✅ Приветствие сохранено.")


async def _is_chat_admin(update, context):
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat:
        return False
    if is_admin(update):
        return True
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


async def _target_from_reply(update):
    msg = update.effective_message
    if msg and msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
        if target.is_bot:
            return None
        return target
    return None


async def _moderation_guard(update, context):
    if not update.effective_chat or update.effective_chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text("Эта команда работает только в группах.")
        return False
    if not await _is_chat_admin(update, context):
        await update.effective_message.reply_text("⛔ Команда доступна администраторам чата.")
        return False
    return True


async def warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника командой /warn или !пред.")
        return
    with db() as conn:
        _touch_member(conn, update.effective_chat.id, target)
        conn.execute(
            "UPDATE iris_members SET warns=warns+1 WHERE chat_id=%s AND user_id=%s",
            (update.effective_chat.id, target.id),
        )
        row = conn.execute(
            "SELECT warns FROM iris_members WHERE chat_id=%s AND user_id=%s",
            (update.effective_chat.id, target.id),
        ).fetchone()
        conn.commit()
    await update.effective_message.reply_text(
        f"⚠️ {target.mention_html()} получил предупреждение ({row['warns']}/3).",
        parse_mode="HTML",
    )
    if row["warns"] >= 3:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id, target.id)
            await update.effective_message.reply_text("🚫 Три предупреждения — участник заблокирован.")
        except Exception:
            await update.effective_message.reply_text("Не удалось заблокировать участника. Проверьте права бота.")


async def unwarn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника командой /unwarn или !снятьпред.")
        return
    with db() as conn:
        _touch_member(conn, update.effective_chat.id, target)
        conn.execute(
            "UPDATE iris_members SET warns=GREATEST(warns-1, 0) WHERE chat_id=%s AND user_id=%s",
            (update.effective_chat.id, target.id),
        )
        conn.commit()
    await update.effective_message.reply_text(f"✅ Предупреждение снято у {target.mention_html()}.", parse_mode="HTML")


async def mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника: /mute 10m или !мут 10m.")
        return
    args = _args(update, context)\n    raw = args[0].lower() if args else "10m"
    match = re.fullmatch(r"(\d+)([mhd])", raw)
    if not match:
        await update.effective_message.reply_text("Укажите срок: 10m, 2h или 1d.")
        return
    amount = int(match.group(1))
    unit = {"m": 60, "h": 3600, "d": 86400}[match.group(2)]
    if amount < 1 or amount > 30 and match.group(2) == "d":
        await update.effective_message.reply_text("Срок должен быть от 1 минуты до 30 дней.")
        return
    until = time.time() + amount * unit
    try:
        await context.bot.restrict_chat_member(
            update.effective_chat.id, target.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until,
        )
        await update.effective_message.reply_text(f"🔇 {target.mention_html()} ограничен на {raw}.", parse_mode="HTML")
    except Exception:
        await update.effective_message.reply_text("Не удалось выдать мут. Проверьте права бота.")


async def unmute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника командой /unmute или !размут.")
        return
    try:
        await context.bot.restrict_chat_member(
            update.effective_chat.id, target.id,
            permissions=ChatPermissions(
                can_send_messages=True, can_send_audios=True, can_send_documents=True,
                can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
                can_add_web_page_previews=True,
            ),
        )
        await update.effective_message.reply_text(f"🔊 Мут снят с {target.mention_html()}.", parse_mode="HTML")
    except Exception:
        await update.effective_message.reply_text("Не удалось снять мут. Проверьте права бота.")


async def ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника командой /ban или !бан.")
        return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, target.id)
        await update.effective_message.reply_text(f"🚫 {target.mention_html()} заблокирован.", parse_mode="HTML")
    except Exception:
        await update.effective_message.reply_text("Не удалось заблокировать участника. Проверьте права бота.")


async def unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _moderation_guard(update, context):
        return
    args = _args(update, context)\n    if not args or not args[0].isdigit():
        await update.effective_message.reply_text("Использование: /unban USER_ID.")
        return
    try:
        await context.bot.unban_chat_member(update.effective_chat.id, int(args[0]), only_if_banned=True)
        await update.effective_message.reply_text("✅ Блокировка снята.")
    except Exception:
        await update.effective_message.reply_text("Не удалось снять блокировку.")


async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user = update.effective_chat, update.effective_user
    if not chat or chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text("Профиль доступен в группах.")
        return
    target = await _target_from_reply(update) or user
    with db() as conn:
        _touch_member(conn, chat.id, target)
        row = conn.execute(
            "SELECT xp, coins, warns, reputation FROM iris_members WHERE chat_id=%s AND user_id=%s",
            (chat.id, target.id),
        ).fetchone()
        conn.commit()
    level = int((row["xp"] / 10) ** 0.5) + 1
    await update.effective_message.reply_text(
        f"👤 Профиль {target.first_name}\n⭐ Уровень: {level}\n✨ Опыт: {row['xp']}\n"
        f"💰 Монеты: {row['coins']}\n⚠️ Предупреждения: {row['warns']}/3\n"
        f"❤️ Репутация: {row['reputation']}"
    )


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await profile(update, context)


async def top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        return
    with db() as conn:
        rows = conn.execute(
            "SELECT first_name, xp, coins FROM iris_members WHERE chat_id=%s ORDER BY xp DESC LIMIT 10",
            (chat.id,),
        ).fetchall()
    if not rows:
        await update.effective_message.reply_text("Рейтинг пока пуст. Общайтесь, чтобы получать опыт!")
        return
    lines = ["🏆 Топ участников по опыту:"]
    for i, row in enumerate(rows, 1):
        lines.append(f"{i}. {row['first_name']} — ⭐ {row['xp']} | 💰 {row['coins']}")
    await update.effective_message.reply_text("\n".join(lines))


async def reputation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user = update.effective_chat, update.effective_user
    target = await _target_from_reply(update)
    if not target:
        await update.effective_message.reply_text("Ответьте на сообщение участника командой /rep или !реп.")
        return
    if target.id == user.id:
        await update.effective_message.reply_text("Себе репутацию повышать нельзя 🙂")
        return
    with db() as conn:
        _touch_member(conn, chat.id, target)
        conn.execute(
            "UPDATE iris_members SET reputation=reputation+1 WHERE chat_id=%s AND user_id=%s",
            (chat.id, target.id),
        )
        conn.commit()
    await update.effective_message.reply_text(f"❤️ Репутация {target.first_name} повышена на 1.")


async def help_iris(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "🌸 Команды KorGram / Iris\n\n"
        "👤 /profile или !профиль — профиль\n"
        "💰 /balance или !баланс — баланс\n"
        "🏆 /top или !топ — рейтинг\n"
        "❤️ /rep или !реп (ответом) — репутация\n\n"
        "🛡️ Модерация (ответом): /warn, /unwarn, /mute 10m, /unmute, /ban\n"
        "🚫 /unban USER_ID — снять бан\n"
        "👋 /setwelcome Текст — приветствие\n"
        "ℹ️ /irishelp — помощь. Бот должен быть администратором группы."
    )


def register_iris_handlers(app):
    app.add_handler(CommandHandler("irishelp", help_iris))
    app.add_handler(CommandHandler(["profile", "профиль"], profile))
    app.add_handler(CommandHandler(["balance", "баланс"], balance))
    app.add_handler(CommandHandler(["top", "топ"], top))
    app.add_handler(CommandHandler(["rep", "реп"], reputation))
    app.add_handler(CommandHandler(["warn", "пред"], warn))
    app.add_handler(CommandHandler(["unwarn", "снятьпред"], unwarn))
    app.add_handler(CommandHandler(["mute", "мут"], mute))
    app.add_handler(CommandHandler(["unmute", "размут"], unmute))
    app.add_handler(CommandHandler(["ban", "бан"], ban))
    app.add_handler(CommandHandler(["unban", "разбан"], unban))
    app.add_handler(CommandHandler("setwelcome", set_welcome))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_members))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, track_activity), group=5)
    app.add_handler(MessageHandler(
        filters.Regex(r"^!(профиль|баланс|топ|реп|пред|снятьпред|мут|размут|бан|разбан)(?:\s|$)"),
        _bang_router,
    ))


async def _bang_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.effective_message.text.strip()
    command, *args = text[1:].split()
    context.args = args
    handlers = {
        "профиль": profile, "баланс": balance, "топ": top, "реп": reputation,
        "пред": warn, "снятьпред": unwarn, "мут": mute, "размут": unmute,
        "бан": ban, "разбан": unban,
    }
    await handlers[command](update, context)
