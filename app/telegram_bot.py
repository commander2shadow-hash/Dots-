import logging
import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .models import Message
from .agent import answer

log = logging.getLogger(__name__)

def authorized(update):
    user = update.effective_user
    return bool(user and settings.allowed_telegram_ids and user.id in settings.allowed_telegram_ids)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Shadow is online." if authorized(update) else "This bot is private.")

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        await update.message.reply_text("This bot is private.")
        return
    text = (update.message.text or "").strip()
    if not text:
        return
    chat_id = str(update.effective_chat.id)
    db = SessionLocal()
    try:
        rows = db.scalars(select(Message).where(Message.channel == "telegram", Message.conversation_id == chat_id).order_by(Message.id.desc()).limit(20)).all()
        history = [{"role": m.role, "content": m.content} for m in reversed(rows)]
        history.append({"role": "user", "content": text})
        db.add(Message(channel="telegram", conversation_id=chat_id, role="user", content=text))
        db.commit()
        try:
            reply = await answer(history)
        except Exception:
            log.exception("Telegram agent error")
            reply = "I couldn't complete that request. Check the Shadow service configuration and logs."
        db.add(Message(channel="telegram", conversation_id=chat_id, role="assistant", content=reply))
        db.commit()
        await update.message.reply_text(reply[:4000])
    finally:
        db.close()

def run_bot():
    if not settings.telegram_bot_token or not settings.allowed_telegram_ids:
        return
    asyncio.set_event_loop(asyncio.new_event_loop())
    app = Application.builder().token(settings.telegram_bot_token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.run_polling(close_loop=False)
