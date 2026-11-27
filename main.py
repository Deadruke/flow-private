import asyncio
import logging
import os
import sqlite3
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.exceptions import TelegramAPIError

# ---------------- CONFIG ----------------

TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "10000"))

if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN is missing")

if not ADMIN_ID:
    raise RuntimeError("ADMIN_ID is missing")

# ---------------- DATABASE ----------------

Path("data").mkdir(exist_ok=True)

db = sqlite3.connect("data/flow.db", check_same_thread=False)

db.execute("""
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    content TEXT,
    media_type TEXT,
    media_id TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
db.commit()

def save_message(message: Message):
    media_type = None
    media_id = None

    if message.photo:
        media_type = "photo"
        media_id = message.photo[-1].file_id
    elif message.video:
        media_type = "video"
        media_id = message.video.file_id
    elif message.document:
        media_type = "document"
        media_id = message.document.file_id
    elif message.voice:
        media_type = "voice"
        media_id = message.voice.file_id
    elif message.audio:
        media_type = "audio"
        media_id = message.audio.file_id

    content = message.text or message.caption or ""

    db.execute(
        """INSERT INTO messages
        (user_id, username, content, media_type, media_id)
        VALUES (?, ?, ?, ?, ?)""",
        (
            message.from_user.id,
            message.from_user.username or "",
            content,
            media_type,
            media_id
        )
    )
    db.commit()

# ---------------- BOT ----------------

bot = Bot(token=TOKEN)
dp = Dispatcher()


@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "🚀 Добро пожаловать в Flow Private!\n\n"
        "Я сохраняю сообщения и медиа, которые ты отправляешь мне.\n\n"
        "/help — список команд\n"
        "/archive — последние сохранённые сообщения"
    )


@dp.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "📚 Команды Flow Private:\n\n"
        "/start — главное меню\n"
        "/help — помощь\n"
        "/archive — архив сообщений"
    )


@dp.message(Command("archive"))
async def archive(message: Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("Эта команда доступна только владельцу.")
        return

    rows = db.execute(
        """SELECT id, username, content, media_type, created_at
        FROM messages ORDER BY id DESC LIMIT 10"""
    ).fetchall()

    if not rows:
        await message.answer("Архив пока пуст.")
        return

    result = ["📦 Последние сообщения:\n"]

    for row in rows:
        msg_id, username, content, media_type, created = row
        description = content or f"[{media_type or 'медиа'}]"
        result.append(
            f"#{msg_id} | @{username or 'без username'}\n"
            f"{description[:250]}\n"
            f"{created}\n"
        )

    await message.answer("\n".join(result))


@dp.message(F.chat.type == "private")
async def receive_message(message: Message):
    if message.from_user.id == ADMIN_ID:
        return

    save_message(message)

    await message.answer("Сохранено в Flow Private.")

    try:
        await bot.copy_message(
            chat_id=ADMIN_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id
        )
    except TelegramAPIError:
        logging.exception("Could not forward received message")


# ---------------- WEB SERVER ----------------

async def health(request):
    return web.json_response({
        "status": "ok",
        "service": "Flow Private"
    })


async def main():
    logging.basicConfig(level=logging.INFO)

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

    logging.info("Flow Private web server started on port %s", PORT)

    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()
        db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
