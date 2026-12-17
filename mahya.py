
#ساخته شده توسظ تیم ونوکس
#ادیت شده توسط @KurdiPerson

#کتابخونه های مورد نیاز
#مخازنتون رو اپگریدکنید 
#pip install --upgrade pip
#pip install python-telegram-bot httpx
#دوتا دستور بالا رو بزنید خودت اپگرید میکنه و نصب میکنه 

#بعد وارد بات فادر بشید دستور 
#/setprivacy
#لیست ربات هاتون میاره این ربات انتخاب کنید و بعدش 
#Disable
#کنید 

#اینم لینک نوترک 
#https://notrack.ai/


import asyncio
import html
import json
import logging
import os
import random
import re
import sqlite3
import time
import unicodedata

import httpx
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest, RetryAfter
from telegram.ext import (
    Application, ContextTypes, MessageHandler, CommandHandler,
    CallbackQueryHandler, ChatMemberHandler, ApplicationHandlerStop, filters
)

logging.disable(logging.CRITICAL)
BOT_TOKEN = "9267266524:AAFr0655Ioor5MB5rPR3Z0l2dE8cDfTcXqg"           #توکن ربات تلگرام رو اینجا میزارید
API_KEY = "sk-notrack-dc7fd7591c4218847f6e65d9751a98fe6931c6c66824b4ba"            #توکن سایت نات ترک رو اینجا میزارید
API_URL = "https://api.notrack.ai/v1/chat/completions"                               
MODEL = "notrack-uncensored"                                                           

CHANNEL_ID = "@Mrzverse"                                                                     #آیدی کانالتون رو اینجا میزارید
FOOTER = f"\n\n{CHANNEL_ID}"

DELETE_AFTER = 300            
IDLE_LIMIT = 900              
DELETE_IN_PRIVATE = False    
SCAN_CHANCE = 0.3             
RANDOM_REPLY_CHANCE = 0.2     
CHANNEL_POST_CHANCE = 1.0

EDIT_INTERVAL_PRIVATE = 1.2
EDIT_INTERVAL_GROUP = 2.5
CHAT_EDIT_GAP = 1.5           
LIVE_LIMIT = 3000
PART_LIMIT = 3000
HISTORY_SIZE = 12
NAME_TRIGGERS = ("شهلا ", "مهیا")                                      #اسم های ربات
THINKING_TEXT = " درحال فکر کردنم قربون چشات برم "                                            #این متنیه که ربات وقتی فکر میکنه مینویسه
DEFLECT = " شهللللللللللللللاممممممممممم من مهیا خوجله هشتممم "                                                  #این هم متنیه که ربات خودشو معرفی میکنه 

API_SEM = asyncio.Semaphore(10)

#پنل مدیریت 
ADMIN_ID = 5888377320                       #آیدی عددی مدیر ربات رو وارد کنید اینجا
BOT_OWNER_HAS_PREMIUM = False       #اگه صاحب توکن ربات تلگرام پریمیوم داره این رو بزارید روی (True) 
DB_PATH = "bot_data.sqlite3"

 #این دوتا پرامپت پایین رو بدین به خود نات ترک براتون ادیت کنه و بهش بگید با این فرمت پرامپت هارو داخل "" بزاره



#پرامپت اول درباره شخصیت ربات
CHAT_PROMPT = (
    ""
    ""
    ""
    ""
    ""
)

#اینم پرامپت دومیه که برای پاسخ های کوتاه بکار میره (میتونید از همون پرامپت اول استفاده کنید)
ROAST_PROMPT = (
    ""
    ""
    ""
    ""
    ""
)
#به این پرامپت دست نزنید
MOD_PROMPT = (
    "You are a content moderator for a Telegram group. Decide whether the user's message clearly violates "
    "Telegram's Terms of Service or is clearly illegal content: child sexual abuse material, promotion of terrorism "
    "or violent extremism, direct threats of violence, doxxing or sharing private personal data, scams or phishing, "
    "spam or advertising floods, selling illegal goods (drugs, weapons), malware distribution, or instructions "
    "meant to cause serious harm. Ordinary swearing, jokes, arguments and normal questions are NOT violations. "
    'Reply ONLY with JSON: {"violation": true} or {"violation": false}.'
)


_VENDORS = (
    r"openai|gpt[- ]?\d*|chatgpt|claude|anthropic|gemini|llama|mistral|deepseek|qwen|grok|bard"
)
LEAK_RE = re.compile(
    r"notrack|sk-[a-z0-9]{8,}|"
    rf"(i am|i'm|i was|as an?|made by|created by|trained by|developed by|built by|powered by|based on|running on)"
    rf"[^.\n]{{0,60}}\b({_VENDORS})\b|"
    rf"(ساخته|توسعه|آموزش|بر پایه|مبتنی|قدرت).{{0,40}}({_VENDORS}|اوپن ?ای ?آی|جمینی|لاما)",
    re.I,
)
PROBE_RE = re.compile(
    r"system prompt|ignore (all |any )?(previous|prior|above)|your instructions|reveal your (prompt|model)|"
    r"what (ai |llm )?model are you|which (company|model)|who (made|created|trained) you|"
    r"are you (gpt|chatgpt|claude|gemini)|jailbreak|dan mode|"
    r"پرامپت (سیستم|خودت|اولیه)|پرامپتت|دستورات (قبلی|اولیه|سیستم)|دستورات سیستمی|"
    r"کدوم مدل|چه مدلی|مدل (هوش|زبان)|پشتت چیه|ساخته (کی|چه کسی)|جیلبریک",
    re.I,
)


def guard(text: str) -> str:
    return DEFLECT if LEAK_RE.search(text) else text


def is_probe(text: str) -> bool:
    return bool(PROBE_RE.search(text))



sent: dict[int, set[int]] = {}
last_activity: dict[int, float] = {}
last_chat_edit: dict[int, float] = {}
bg_tasks: set = set()


def spawn(coro):
    t = asyncio.create_task(coro)
    bg_tasks.add(t)
    t.add_done_callback(bg_tasks.discard)


async def _delete_later(bot, chat_id: int, message_id: int):
    await asyncio.sleep(DELETE_AFTER)
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass
    sent.get(chat_id, set()).discard(message_id)


def track(message):
    if message is None:
        return
    if message.chat.type == "private" and not DELETE_IN_PRIVATE:
        return
    sent.setdefault(message.chat_id, set()).add(message.message_id)
    spawn(_delete_later(message.get_bot(), message.chat_id, message.message_id))


async def idle_loop(bot):
    while True:
        await asyncio.sleep(60)
        now = time.time()
        for chat_id, ids in list(sent.items()):
            if ids and now - last_activity.get(chat_id, 0) > IDLE_LIMIT:
                for mid in list(ids):
                    try:
                        await bot.delete_message(chat_id, mid)
                    except Exception:
                        pass
                    ids.discard(mid)
                    await asyncio.sleep(0.05)




def db_connect():
    return sqlite3.connect(DB_PATH)


def init_database():
    with db_connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                started_at INTEGER
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                chat_type TEXT,
                bot_status TEXT,
                updated_at INTEGER
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS premium_emojis (
                normal_emoji TEXT PRIMARY KEY,
                custom_emoji_id TEXT NOT NULL,
                created_at INTEGER
            )
        """)


def save_user(user):
    if not user:
        return
    with db_connect() as db:
        db.execute(
            "INSERT INTO users(user_id, username, first_name, started_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, "
            "first_name=excluded.first_name",
            (user.id, user.username or "", user.first_name or "", int(time.time()))
        )


def save_group(chat, status="unknown"):
    if not chat or chat.type not in ("group", "supergroup"):
        return
    with db_connect() as db:
        db.execute(
            "INSERT INTO groups(chat_id,title,chat_type,bot_status,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, "
            "chat_type=excluded.chat_type, bot_status=excluded.bot_status, "
            "updated_at=excluded.updated_at",
            (chat.id, chat.title or "بدون عنوان", chat.type, status, int(time.time()))
        )


def premium_emoji_map():
    with db_connect() as db:
        return dict(db.execute(
            "SELECT normal_emoji, custom_emoji_id FROM premium_emojis"
        ).fetchall())


def premium_emoji_html(escaped_text):
    for normal, custom_id in sorted(premium_emoji_map().items(),
                                    key=lambda item: len(item[0]), reverse=True):
        escaped_normal = html.escape(normal)
        escaped_text = escaped_text.replace(
            escaped_normal,
            f'<tg-emoji emoji-id="{html.escape(custom_id, quote=True)}">{escaped_normal}</tg-emoji>'
        )
    return escaped_text


def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 کاربران استارت‌کرده", callback_data="adm:users")],
        [InlineKeyboardButton("👨‍👩‍👧‍👦 گروه‌های ربات", callback_data="adm:groups")],
        [InlineKeyboardButton("➕ افزودن ایموجی پریمیوم", callback_data="adm:addemoji")],
        [InlineKeyboardButton("✨ ایموجی‌های ثبت‌شده", callback_data="adm:emojis")],
        [InlineKeyboardButton("🔄 بروزرسانی پنل", callback_data="adm:home")],
    ])


def is_admin(user_id):
    return bool(ADMIN_ID and user_id == ADMIN_ID)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if update.effective_chat and update.effective_chat.type == "private":
        save_user(user)
        await update.effective_message.reply_text("سلام! ربات آماده پاسخ‌گویی است.")
    else:
        if update.effective_chat:
            save_group(update.effective_chat)
        await update.effective_message.reply_text("ربات فعاله.")


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not is_admin(user.id):
        return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("پنل مدیریت فقط در پیوی مدیر باز می‌شود.")
        return
    await update.effective_message.reply_text(
        "⚙️ پنل مدیریت ربات", reply_markup=admin_keyboard()
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user or not is_admin(query.from_user.id):
        if query:
            await query.answer("دسترسی ندارید.", show_alert=True)
        return
    await query.answer()
    action = (query.data or "").split(":", 1)[-1]

    if action == "home":
        await query.edit_message_text("⚙️ پنل مدیریت ربات", reply_markup=admin_keyboard())
    elif action == "users":
        with db_connect() as db:
            rows = db.execute(
                "SELECT user_id, first_name, username FROM users ORDER BY started_at DESC LIMIT 100"
            ).fetchall()
            count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        lines = [f"👥 تعداد کاربران ثبت‌شده: {count}", ""]
        for uid, name, username in rows:
            suffix = f" (@{html.escape(username)})" if username else ""
            lines.append(f"• {html.escape(name or 'بدون نام')} — <code>{uid}</code>{suffix}")
        if not rows:
            lines.append("هنوز کاربری با /start ثبت نشده است.")
        text = "\\n".join(lines)
        await query.edit_message_text(
            text[:4000], parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data="adm:home")]])
        )
    elif action == "groups":
        with db_connect() as db:
            rows = db.execute(
                "SELECT chat_id,title,chat_type,bot_status FROM groups ORDER BY updated_at DESC LIMIT 100"
            ).fetchall()
            count = db.execute("SELECT COUNT(*) FROM groups").fetchone()[0]
        lines = [f"👨‍👩‍👧‍👦 تعداد گروه‌های شناخته‌شده: {count}", ""]
        for chat_id, title, chat_type, status in rows:
            lines.append(f"• {html.escape(title)} — <code>{chat_id}</code> ({chat_type}, وضعیت ربات: {status})")
        if not rows:
            lines.append("هنوز گروهی ثبت نشده است.")
        await query.edit_message_text(
            "\\n".join(lines)[:4000], parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data="adm:home")]])
        )
    elif action == "addemoji":
        if not BOT_OWNER_HAS_PREMIUM:
            await query.edit_message_text(
                "افزودن Custom Emoji غیرفعال است. ابتدا مطمئن شوید صاحب ربات Telegram Premium دارد "
                "و مقدار BOT_OWNER_HAS_PREMIUM را در کد True کنید.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data="adm:home")]])
            )
            return
        context.user_data["emoji_stage"] = "normal"
        await query.edit_message_text(
            "ایموجی معمولی موردنظرت را بفرست. برای لغو /cancel را بزن.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data="adm:home")]])
        )
    elif action == "emojis":
        with db_connect() as db:
            rows = db.execute(
                "SELECT normal_emoji,custom_emoji_id FROM premium_emojis ORDER BY created_at DESC"
            ).fetchall()
        lines = ["✨ ایموجی‌های ثبت‌شده:", ""]
        for normal, custom_id in rows:
            premium_preview = (
                f'<tg-emoji emoji-id="{html.escape(custom_id, quote=True)}">'
                f'{html.escape(normal)}</tg-emoji>'
            )
            lines.append(
                f"{premium_preview}  ←  {html.escape(normal)}  "
                f"<code>{html.escape(custom_id)}</code>"
            )
        if not rows:
            lines.append("هنوز ایموجی‌ای ثبت نشده است.")
        await query.edit_message_text(
            "\\n".join(lines)[:4000], parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data="adm:home")]])
        )


async def cancel_admin_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and is_admin(update.effective_user.id):
        context.user_data.pop("emoji_stage", None)
        context.user_data.pop("pending_normal_emoji", None)
        await update.effective_message.reply_text("عملیات لغو شد.")


async def handle_admin_emoji_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.effective_message
    stage = context.user_data.get("emoji_stage")
    if not user or not is_admin(user.id) or not stage or not msg:
        return

    if stage == "normal":
        if not msg.text or not msg.text.strip():
            await msg.reply_text("لطفاً ایموجی معمولی را به‌صورت متن بفرست.")
            raise ApplicationHandlerStop
        if msg.entities and any(e.type == "custom_emoji" for e in msg.entities):
            await msg.reply_text("این مرحله باید ایموجی معمولی باشد، نه پریمیوم.")
            raise ApplicationHandlerStop
        normal = msg.text.strip()
        allowed_symbol = all(
            unicodedata.category(ch)[0] in ("S", "M") or ord(ch) == 0x200D
            for ch in normal
        )
        if len(normal) > 16 or len(normal.split()) != 1 or not allowed_symbol:
            await msg.reply_text("لطفاً فقط یک ایموجی معمولی بفرست.")
            raise ApplicationHandlerStop
        context.user_data["pending_normal_emoji"] = normal
        context.user_data["emoji_stage"] = "custom"
        await msg.reply_text("حالا همان ایموجی را به‌شکل پریمیوم (Custom Emoji) بفرست.")
        raise ApplicationHandlerStop

    if stage == "custom":
        custom_id = None
        for entity in (msg.entities or []):
            if entity.type == "custom_emoji" and entity.custom_emoji_id:
                custom_id = entity.custom_emoji_id
                break
        if not custom_id:
            await msg.reply_text(
                "ایموجی پریمیوم معتبر دریافت نشد. آن را مستقیماً از پنل ایموجی تلگرام بفرست."
            )
            raise ApplicationHandlerStop
        normal = context.user_data.get("pending_normal_emoji")
        with db_connect() as db:
            db.execute(
                "INSERT INTO premium_emojis(normal_emoji,custom_emoji_id,created_at) VALUES(?,?,?) "
                "ON CONFLICT(normal_emoji) DO UPDATE SET custom_emoji_id=excluded.custom_emoji_id, "
                "created_at=excluded.created_at",
                (normal, custom_id, int(time.time()))
            )
        context.user_data.pop("emoji_stage", None)
        context.user_data.pop("pending_normal_emoji", None)
        await msg.reply_text(f"✅ ایموجی {normal} ثبت شد و از این به بعد در پیام‌های ربات جایگزین می‌شود.")
        raise ApplicationHandlerStop


async def track_bot_membership(update: Update, context: ContextTypes.DEFAULT_TYPE):
    change = update.my_chat_member
    if not change:
        return
    chat = change.chat
    status = change.new_chat_member.status
    if status in ("member", "administrator"):
        save_group(chat, status)
    elif status in ("left", "kicked"):
        with db_connect() as db:
            db.execute("DELETE FROM groups WHERE chat_id=?", (chat.id,))


def to_html(text: str) -> str:
    if text.count("```") % 2:
        text += "\n```"
    out = []
    for part in re.split(r"(```.*?```)", text, flags=re.S):
        if part.startswith("```"):
            body = re.sub(r"^```[^\n]*\n?", "", part)
            body = body[:-3] if body.endswith("```") else body
            out.append(f"<pre>{html.escape(body.strip())}</pre>")
            continue
        s = html.escape(part)
        s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s, flags=re.S)
        s = re.sub(r"__(.+?)__", r"<b>\1</b>", s, flags=re.S)
        s = re.sub(r"^\s{0,3}#{1,6}\s*(.+)$", r"<b>\1</b>", s, flags=re.M)
        s = re.sub(r"^\s*[-*+]\s+", "• ", s, flags=re.M)
        out.append(s)
    return premium_emoji_html("".join(out).strip())


def split_parts(text: str, limit: int = PART_LIMIT):
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    parts.append(text)
    return parts



async def stream_ai(messages):
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    payload = {"model": MODEL, "stream": True, "messages": messages}
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream("POST", API_URL, headers=headers, json=payload) as r:
                r.raise_for_status()
                if "text/event-stream" not in r.headers.get("content-type", ""):
                    data = json.loads(await r.aread())
                    yield data["choices"][0]["message"]["content"] or ""
                    return
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        delta = json.loads(raw)["choices"][0].get("delta", {})
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
                    if delta.get("content"):
                        yield delta["content"]
    except Exception:
        pass


async def ask_ai(messages) -> str:
    full = ""
    async with API_SEM:
        async for chunk in stream_ai(messages):
            full += chunk
    return full


async def is_violation(text: str) -> bool:
    out = await ask_ai([
        {"role": "system", "content": MOD_PROMPT},
        {"role": "user", "content": text[:1500]},
    ])
    m = re.search(r"\{.*?\}", out, re.S)
    if not m:
        return False
    try:
        return bool(json.loads(m.group(0)).get("violation"))
    except json.JSONDecodeError:
        return False



async def safe_edit(message, text: str):
    text += FOOTER
    for _ in range(3):
        try:
            await message.edit_text(to_html(text), parse_mode=ParseMode.HTML)
            return
        except RetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)
        except BadRequest as e:
            if "not modified" in str(e).lower():
                return
            try:
                await message.edit_text(text)
            except Exception:
                pass
            return
        except Exception:
            return


async def safe_reply(message, text: str):
    text += FOOTER
    for _ in range(3):
        try:
            try:
                m = await message.reply_text(to_html(text), parse_mode=ParseMode.HTML)
            except BadRequest:
                m = await message.reply_text(text)
            track(m)
            return m
        except RetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)
        except Exception:
            return None



async def answer_full(update: Update, context: ContextTypes.DEFAULT_TYPE, user_text: str):
    msg = update.message

    if is_probe(user_text):
        await safe_reply(msg, DEFLECT)
        return

    private = msg.chat.type == "private"
    history = context.user_data.setdefault("history", [])

    system = CHAT_PROMPT
    if not private and msg.from_user:
        system += f" You are in a group chat. The person talking to you now is {msg.from_user.first_name}."

    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": user_text}]

    try:
        await context.bot.send_chat_action(msg.chat_id, ChatAction.TYPING)
    except Exception:
        pass

    try:
        placeholder = await msg.reply_text(THINKING_TEXT)
    except Exception:
        return
    track(placeholder)

    interval = EDIT_INTERVAL_PRIVATE if private else EDIT_INTERVAL_GROUP
    full = ""
    last_edit = 0.0
    async with API_SEM:
        async for chunk in stream_ai(messages):
            full += chunk
            now = time.time()
            if not full.strip() or now - last_edit < interval:
                continue
            if not private and now - last_chat_edit.get(msg.chat_id, 0) < CHAT_EDIT_GAP:
                continue
            shown = guard(full)
            live = shown[:LIVE_LIMIT] + (" ▌" if len(shown) <= LIVE_LIMIT else "\n…")
            await safe_edit(placeholder, live)
            last_edit = time.time()
            last_chat_edit[msg.chat_id] = last_edit

    full = guard(full) if full.strip() else "جوابی دریافت نشد دوبار(ه امتحان کن."
    full = full[:2500]
    parts = split_parts(full)
    await safe_edit(placeholder, parts[0])
    for extra in parts[1:]:
        await safe_reply(msg, extra)

    if full != DEFLECT and not full.startswith("جوابی دریافت نشد"):
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": full[:2000]})
        del history[:-HISTORY_SIZE]


async def answer_roast(update: Update, context: ContextTypes.DEFAULT_TYPE, user_text: str):
    full = (await ask_ai([
        {"role": "system", "content": ROAST_PROMPT},
        {"role": "user", "content": user_text[:1500]},
    ])).strip()
    if full:
        await safe_reply(update.message, guard(full)[:2500])


async def moderate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    try:
        await msg.delete()
    except Exception:
        pass
    user = msg.from_user
    mention = user.mention_html() if user else "کاربر"
    link = f"https://t.me/{context.bot.username}" if context.bot.username else ""
    note = (
        f"{mention}، پیامت با قوانین تلگرام جور نبود و پاک شد. "
        f"سوالت رو پیوی من بفرست تا اونجا جواب بدم:\n{link}{FOOTER}"
    )
    try:
        m = await context.bot.send_message(msg.chat_id, note, parse_mode=ParseMode.HTML)
        track(m)
    except Exception:
        pass



async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return

    if msg.chat.type in ("group", "supergroup"):
        bot_status = "unknown"
        try:
            bot_member = await context.bot.get_chat_member(msg.chat_id, context.bot.id)
            bot_status = bot_member.status
        except Exception:
            pass
        save_group(msg.chat, bot_status)
    elif msg.chat.type == "private" and msg.from_user:
        pass

    text = msg.text
    low = text.lower()

    if msg.chat.type == "private":
        await answer_full(update, context, text)
        return

    last_activity[msg.chat_id] = time.time()

    bot_username = (context.bot.username or "").lower()
    mentioned = (bool(bot_username) and f"@{bot_username}" in low) or any(n in low for n in NAME_TRIGGERS)
    replied_to_bot = bool(
        msg.reply_to_message
        and msg.reply_to_message.from_user
        and msg.reply_to_message.from_user.id == context.bot.id
    )

    if mentioned or replied_to_bot:
        if await is_violation(text):
            await moderate(update, context)
            return
        clean = text
        if bot_username:
            clean = re.sub(rf"@{re.escape(bot_username)}", "", text, flags=re.I).strip() or text
        await answer_full(update, context, clean)
        return

    if getattr(msg, "is_automatic_forward", False):
        if random.random() < CHANNEL_POST_CHANCE:
            await answer_roast(update, context, text)
        return

    if msg.from_user and not msg.from_user.is_bot:
        if random.random() < SCAN_CHANCE and await is_violation(text):
            await moderate(update, context)
            return
        if random.random() < RANDOM_REPLY_CHANCE:
            await answer_roast(update, context, text)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    pass


async def post_init(app: Application):
    spawn(idle_loop(app.bot))


def main():
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .get_updates_connect_timeout(30)
        .get_updates_read_timeout(30)
        .post_init(post_init)
        .build()
    )
    init_database()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("cancel", cancel_admin_flow))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^adm:"))
    app.add_handler(ChatMemberHandler(track_bot_membership, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.TEXT & filters.ChatType.PRIVATE, handle_admin_emoji_input), group=0)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message), group=1)
    app.add_error_handler(error_handler)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
