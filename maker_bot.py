"""
ربات سلف‌ساز (Self Maker)
هر کاربر داخل ربات لاگین می‌کنه و یه نسخه‌ی مخصوص خودش از mozi.py (سلف) روی سرور اجرا میشه.
- هر سلف یه پروسه‌ی جداست و با api_id / api_hash خودِ کاربر اجرا میشه
  (ربات می‌تونه بعد از تأیید کدِ my.telegram.org خودش api رو بگیره، یا کاربر دستی می‌فرسته)
- اشتراک زمان‌دار: تریال رایگان + کد تمدید (ادمین کد می‌سازه)
- اجبار عضویت توی کانال (اختیاری)
- نسخه‌ی ساخته‌شده «ذخیره‌ی پیام پیوی» و «ذخیره‌ی عکس/ویدیوی نابودشونده» نداره.

نصب:
    pip install -r requirements.txt

اجرا (متغیرهای محیطی):
    MAKER_BOT_TOKEN      توکن ربات از @BotFather
    MAKER_API_ID         api_id خودِ ربات سازنده (فقط برای لاگین ربات؛ از my.telegram.org)
    MAKER_API_HASH       api_hash خودِ ربات سازنده
    MAKER_ADMINS         آیدی عددی ادمین‌ها با ویرگول: 123,456  (ادمین‌ها اشتراکشون نامحدوده)
    MAKER_BACKUP_HOURS   (اختیاری) هر چند ساعت بکاپ خودکار به پیوی ادمین‌ها بره؛ پیش‌فرض 24
    MAKER_MAX_USERS      حداکثر تعداد سلف (پیش‌فرض 50)
    MAKER_TRIAL_DAYS     روزهای تریال رایگان برای هر کاربر جدید (پیش‌فرض 3؛ 0 = بدون تریال)
    MAKER_FORCE_CHANNEL  یوزرنیم کانال برای اجبار عضویت، مثل @mychannel (ربات باید ادمین کانال باشه)
    MAKER_SUPPORT        یوزرنیم پشتیبانی برای خرید اشتراک، مثل @admin
    MAKER_SELF_SCRIPT    مسیر mozi.py (پیش‌فرض: mozi.py کنار همین فایل)
    MAKER_DATA           پوشه‌ی داده‌ها (پیش‌فرض: maker_data)

    python maker_bot.py

⚠️ سشن و api هر کاربر دسترسی کامل به اکانتشه؛ فقط روی سروری اجرا کن که بهش اعتماد داری
و پوشه‌ی maker_data رو به کسی نده. ربات خودش توی /start به کاربر می‌گه چی ذخیره میشه.
"""
import asyncio
import http.cookiejar
import json
import os
import random
import re
import secrets
import shutil
import string
import tempfile
import zipfile
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from telethon import Button, TelegramClient, errors, events, types
from telethon.extensions import markdown as tl_markdown

# ====== تنظیمات (یا با متغیر محیطی) ======
BOT_TOKEN = os.environ.get("MAKER_BOT_TOKEN", "8299449752:AAHTv6oq5Nu7VyJPEyRYQ-Bjy_tuB-7u944")          # <-- توکن ربات
API_ID = int(os.environ.get("MAKER_API_ID", "30213358") or 0)      # <-- api_id خودِ ربات سازنده
API_HASH = os.environ.get("MAKER_API_HASH", "74b35d20203b6670dafcc595f81c4e46")             # <-- api_hash خودِ ربات سازنده
MAKER_ADMINS = [int(x) for x in os.environ.get("MAKER_ADMINS", "5888377320").split(",") if x.strip()]
MAX_USERS = int(os.environ.get("MAKER_MAX_USERS", "50"))
TRIAL_DAYS = int(os.environ.get("MAKER_TRIAL_DAYS", "3"))
FORCE_CHANNEL = os.environ.get("MAKER_FORCE_CHANNEL", "PERSIIA_TEAM").strip()
SUPPORT = os.environ.get("MAKER_SUPPORT", "naji77k").strip()
SELF_SCRIPT = os.path.abspath(os.environ.get("MAKER_SELF_SCRIPT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mozi.py")))
DATA_DIR = Path(os.environ.get("MAKER_DATA", "maker_data")).resolve()
LOGIN_TIMEOUT = 900          # ثانیه؛ بعدش لاگین نیمه‌کاره لغو میشه
LOG_MAX_BYTES = 2_000_000
MT_BASE = "https://my.telegram.org"
# ==========================================

DATA_DIR.mkdir(parents=True, exist_ok=True)
try:
    os.chmod(DATA_DIR, 0o700)
except OSError:
    pass
USERS_FILE = DATA_DIR / "users.json"
SUBS_FILE = DATA_DIR / "subs.json"
CODES_FILE = DATA_DIR / "codes.json"
EMOJI_FILE = DATA_DIR / "emoji.json"

bot = TelegramClient(str(DATA_DIR / "maker_bot"), API_ID, API_HASH)
users: dict = {}      # {uid: {"name","created","enabled","invalid","api_id","api_hash","warned","expired"}}
subs: dict = {}       # {uid: زمان انقضا (timestamp)}؛ بعد از حذف سلف هم می‌مونه که با حذف/ساخت دوباره تریال تکرار نشه
codes: dict = {}      # {کد: تعداد روز}
procs: dict = {}      # {uid: {"proc","task","stop","started"}}
logins: dict = {}     # {uid: {...مرحله‌ی لاگین...}}
redeeming: set = set()
PAY_FILE = DATA_DIR / "pay.json"
ORDERS_FILE = DATA_DIR / "orders.json"
pay_cfg: dict = {"card": os.environ.get("MAKER_CARD", "").strip(), "holder": os.environ.get("MAKER_CARD_NAME", "").strip(), "plans": []}
orders: dict = {}      # {oid: {"uid","days","price","status": wait|pending|done|rejected|cancel,"ts"}}
pay_wait: dict = {}    # {uid: oid} منتظر عکس رسید
VIP_FILE = DATA_DIR / "vip.json"
vip_state: dict = {"allowed": [], "pending": {}}   # allowed: uid های مجازِ ساخت/ارتقا به VIP (تاییدشده توسط مدیر) ؛ pending: درخواست‌های منتظر
emoji_map: dict = {}  # {ایموجی معمولی (بدون FE0F): آیدی ایموجی پرمیوم}

# ---------------- ایموجی پرمیوم (custom emoji) ----------------
# هر ایموجی معمولی که توی emoji_map باشه، توی همه‌ی پیام‌های ربات با ایموجی پرمیوم جایگزین میشه.
# اگه تلگرام اجازه نده (ربات صلاحیت نداشته باشه)، خودکار با ایموجی معمولی ارسال میشه.
_VS = "️"
_orig_send, _orig_edit = bot.send_message, bot.edit_message


def emoji_norm(e: str) -> str:
    return (e or "").replace(_VS, "").strip()


def u16slice(s: str, off: int, ln: int) -> str:
    return s.encode("utf-16-le")[off * 2:(off + ln) * 2].decode("utf-16-le", "ignore")


def apply_premium(text: str, ents):
    if not emoji_map or not text:
        return list(ents or [])
    keys = sorted(emoji_map, key=len, reverse=True)
    rx = re.compile("|".join(re.escape(k) + _VS + "?" for k in keys))
    out = list(ents or [])
    for m in list(rx.finditer(text))[:100]:
        doc = emoji_map.get(emoji_norm(m.group(0)))
        if not doc:
            continue
        out.append(types.MessageEntityCustomEmoji(offset=len(text[:m.start()].encode("utf-16-le")) // 2,
                                                  length=len(m.group(0).encode("utf-16-le")) // 2, document_id=int(doc)))
    return out


def _premium_prep(message, k):
    """(متن، kwargs) ← (متن ساده، kwargs با entityهای مارک‌داون + ایموجی پرمیوم) یا None اگه کاری لازم نیست"""
    if not emoji_map or not isinstance(message, str) or k.get("formatting_entities") is not None:
        return None
    pm = k.get("parse_mode", Ellipsis)
    if pm is Ellipsis or pm in ("md", "markdown"):
        text, ents = tl_markdown.parse(message)
    elif pm is None:
        text, ents = message, []
    else:
        return None
    new = apply_premium(text, ents)
    if len(new) == len(ents):
        return None
    k2 = dict(k)
    k2["formatting_entities"], k2["parse_mode"] = new, None
    return text, k2


async def send_message_pe(entity, message="", *a, **k):
    prep = _premium_prep(message, k)
    if prep:
        try:
            return await _orig_send(entity, prep[0], *a, **prep[1])
        except errors.FloodWaitError:
            raise
        except Exception as e:
            print(f"ایموجی پرمیوم قبول نشد؛ با ایموجی معمولی می‌فرستم: {str(e)[:80]}")
    return await _orig_send(entity, message, *a, **k)


async def edit_message_pe(entity, message=None, text=None, *a, **k):
    prep = _premium_prep(text, k)
    if prep:
        try:
            return await _orig_edit(entity, message, prep[0], *a, **prep[1])
        except (errors.FloodWaitError, errors.MessageNotModifiedError):
            raise
        except Exception as e:
            print(f"ایموجی پرمیوم قبول نشد؛ با ایموجی معمولی ویرایش می‌کنم: {str(e)[:80]}")
    return await _orig_edit(entity, message, text, *a, **k)


bot.send_message, bot.edit_message = send_message_pe, edit_message_pe


def parse_emoji_input(text: str, entities):
    """از پیام ادمین جفت‌های {ایموجی: آیدی} درمیاره: یا خودِ ایموجی پرمیوم، یا «👑 5368324170671202286» (خط به خط)"""
    pairs = {}
    for ent in entities or []:
        if isinstance(ent, types.MessageEntityCustomEmoji):
            ch = emoji_norm(u16slice(text, ent.offset, ent.length))
            if ch:
                pairs[ch] = str(ent.document_id)
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(\S+)\s+(\d{8,25})\s*$", line)
        if m:
            pairs[emoji_norm(m.group(1))] = m.group(2)
    return {k: v for k, v in pairs.items() if k and len(k) <= 8 and not any(c.isalnum() for c in k)}


def used_emojis(limit: int = 45) -> str:
    """ایموجی‌هایی که خودِ ربات توی متن‌ها و پیام‌هاش استفاده می‌کنه (برای انتخاب اینکه کدوم رو پرمیوم کنی)"""
    from collections import Counter
    try:
        code = open(__file__, encoding="utf-8").read()
    except OSError:
        return "—"
    cnt = Counter(emoji_norm(c) for c in re.findall(r"[⌀-⏿☀-➿⬀-⯿\U0001F000-\U0001FAFF]", code))
    cnt.pop("", None)
    return " ".join(e for e, _ in cnt.most_common(limit))


def adm_emoji_view():
    lines = "\n".join(f"{k} → `{v}`" for k, v in emoji_map.items()) or "هنوز چیزی ثبت نشده."
    text = ("🎨 ایموجی پرمیوم\n\n" + lines +
            "\n\nهر ایموجی معمولی که اینجا ثبت کنی توی همه‌ی پیام‌های ربات با ایموجی پرمیوم نشون داده میشه. "
            "اگه تلگرام به ربات اجازه نده، همون ایموجی معمولی میاد. (روی خودِ دکمه‌ها ایموجی پرمیوم نمیشه.)")
    kb = [[ibtn("➕ افزودن / تغییر", b"adm:emoadd")],
          [ibtn("📋 ایموجی‌های ربات", b"adm:emoused")]]
    if emoji_map:
        kb.append([ibtn("🗑 حذف یکی", b"adm:emodel"), ibtn("🧹 حذف همه", b"adm:emoreset")])
    kb.append([ibtn("🏠 پنل", b"adm:home")])
    return text, kb

_FA = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

WELCOME = (
    "👋 به ربات سلف‌ساز خوش اومدی!\n\n"
    "اینجا می‌تونی سلف (یوزربات) مخصوص خودت رو بسازی: میو و فارم خودکار، ماهی‌گیری و غذا دادن، ماینر، بانک، "
    "کارخونه، ساعت روی بیو، افک، مترجم، ماشین‌حساب، آزادسازی از زندان و ...\n\n"
    "🔐 برای ساخت باید به اکانتت لاگین کنی: شماره ← api_id و api_hash خودت ← کد تلگرام ← رمز دومرحله‌ای (اگه داری).\n"
    "• سلف فقط روی اکانت خودت و با api خودت کار می‌کنه و دستورها رو از خودِ اکانتت (یا مدیر ربات) می‌نویسی.\n"
    "• سلف معمولی پیام‌های پیوی و مدیای نابودشونده رو ذخیره نمی‌کنه؛ این قابلیت‌ها فقط توی سلف 💎 VIP هست (با تأیید مدیر).\n"
    + (f"🎁 {TRIAL_DAYS} روز اشتراک رایگان برای شروع." if TRIAL_DAYS > 0 else "")
)
HELP_USER = (
    "📖 طرز استفاده\n"
    "از خودِ اکانتت (ترجیحاً توی Saved Messages) بنویس:\n"
    "• راهنما  یا  help — فهرست بخش‌ها\n"
    "• راهنما ماینر — راهنمای هر بخش\n"
    "• meow on 5 — میو هر ۵ دقیقه\n"
    "• farm on — فارم میویی\n"
    "• guide — راهنمای کامل\n"
    "• 💎 فقط VIP: log on / log dir in|out|both / log new|edits|del on|off / ttl on / ریپلای + save\n\n"
    "دستورها هم فارسی کار می‌کنن هم انگلیسی (مثلاً «میو روشن»)."
)


# ---------------- ذخیره‌ی داده‌ها ----------------
def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path: Path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def load_all():
    global users, subs, codes, emoji_map, pay_cfg, orders, vip_state
    pay_cfg = {**pay_cfg, **_load(PAY_FILE, {})}
    orders = _load(ORDERS_FILE, {})
    vip_state = _load(VIP_FILE, {})
    vip_state.setdefault("allowed", [])
    vip_state.setdefault("pending", {})
    users = _load(USERS_FILE, {})
    subs = _load(SUBS_FILE, {})
    codes = _load(CODES_FILE, {})
    emoji_map = _load(EMOJI_FILE, {})


def save_users():
    _save(USERS_FILE, users)


def save_subs():
    _save(SUBS_FILE, subs)


def save_emoji():
    _save(EMOJI_FILE, emoji_map)


def save_codes():
    _save(CODES_FILE, codes)


def user_dir(uid: int) -> Path:
    d = DATA_DIR / "users" / str(uid)
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def wipe_session_files(uid: int):
    for f in user_dir(uid).glob("self.session*"):
        try:
            f.unlink()
        except OSError:
            pass


def fmt_dur(sec: float) -> str:
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m, _ = divmod(r, 60)
    parts = ([f"{d} روز"] if d else []) + ([f"{h} ساعت"] if h else []) + [f"{m} دقیقه"]
    return " و ".join(parts)


def is_admin(uid: int) -> bool:
    return uid in MAKER_ADMINS


def api_of(uid: int):
    u = users.get(str(uid)) or {}
    L = logins.get(uid) or {}
    return int(u.get("api_id") or L.get("api_id") or API_ID), (u.get("api_hash") or L.get("api_hash") or API_HASH)


# ---------------- اشتراک ----------------
def is_expired(uid: int) -> bool:
    return (not is_admin(uid)) and subs.get(str(uid), 0) < time.time()


def sub_text(uid: int) -> str:
    if is_admin(uid):
        return "♾ نامحدود (ادمین)"
    left = subs.get(str(uid), 0) - time.time()
    return f"⏳ {fmt_dur(left)} مونده" if left > 0 else "⛔️ تموم شده"


def renew_hint() -> str:
    return "برای تمدید، کد اشتراک رو از " + (SUPPORT if SUPPORT else "ادمین") + " بگیر و بزن «🎟 تمدید با کد»."


def extend(uid: int, days: float):
    k = str(uid)
    subs[k] = max(subs.get(k, 0), time.time()) + days * 86400
    save_subs()
    u = users.get(k)
    if u:
        u["warned"] = False
        u["expired"] = False
        if subs[k] > time.time():
            u["enabled"] = True
            save_users()
            if not u.get("invalid") and not is_running(uid):
                start_self(uid)
            return
        save_users()


def new_code() -> str:
    a = string.ascii_uppercase + string.digits
    return "MEOW-" + "".join(random.SystemRandom().choice(a) for _ in range(4)) + "-" + "".join(random.SystemRandom().choice(a) for _ in range(4))


def redeem_code(uid: int, code: str) -> str:
    code = re.sub(r"\s", "", code.translate(_FA)).upper()
    days = codes.pop(code, None)
    if not days:
        return "❌ کد نامعتبره یا قبلاً استفاده شده."
    save_codes()
    extend(uid, days)
    return f"✅ {days} روز به اشتراکت اضافه شد.\n{sub_text(uid)}"


# ---------------- خرید اشتراک (کارت به کارت + تأیید ادمین) ----------------
def save_pay():
    _save(PAY_FILE, pay_cfg)


def save_orders():
    _save(ORDERS_FILE, orders)


def pay_ready() -> bool:
    return bool(pay_cfg.get("card")) and bool(pay_cfg.get("plans"))


def fmt_card(c: str) -> str:
    c = re.sub(r"\D", "", c or "")
    return " ".join(c[i:i + 4] for i in range(0, len(c), 4))


def buy_plans_view():
    if not pay_ready():
        return ("🛒 خرید اشتراک\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\nفعلاً خرید خودکار فعال نیست. برای خرید اشتراک با "
                + (("@" + SUPPORT.lstrip("@")) if SUPPORT else "ادمین") + " در ارتباط باش."), [SUB_CLOSE]
    kb = [[ibtn(f"⏳ {p['days']} روز — {int(p['price']):,} تومان", f"buy:p:{i}".encode())]
          for i, p in enumerate(pay_cfg["plans"])]
    kb.append(SUB_CLOSE)
    return "🛒 خرید اشتراک\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\nیکی از پلن‌ها رو انتخاب کن:", kb


def order_text(oid: str) -> str:
    o = orders[oid]
    holder = pay_cfg.get("holder")
    return (f"🧾 سفارش {oid}\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\n"
            f"⏳ مدت اشتراک: {o['days']} روز\n💰 مبلغ قابل پرداخت: {int(o['price']):,} تومان\n"
            f"💳 شماره کارت:\n`{re.sub(chr(92) + 'D', '', pay_cfg['card'])}`\n" + (f"👤 به نام: {holder}\n" if holder else "")
            + "\nبعد از واریز، روی «📸 ارسال رسید» بزن و عکس رسید رو بفرست؛ پس از تأیید مدیر، اشتراکت اضافه میشه.")


async def buy_cb(event, uid: int, data: str):
    if not await joined(uid):
        await event.edit(JOIN_TEXT, buttons=join_kb())
        return
    p = data.split(":")
    if len(p) == 1:
        t, kb = buy_plans_view()
        await event.edit(t, buttons=kb, parse_mode=None)
        return
    act = p[1]
    if act == "p" and len(p) > 2 and p[2].isdigit() and int(p[2]) < len(pay_cfg["plans"]) and pay_ready():
        plan = pay_cfg["plans"][int(p[2])]
        for k, o in orders.items():                      # سفارش‌های نیمه‌کاره‌ی قبلی این کاربر لغو میشن
            if o["uid"] == uid and o["status"] == "wait":
                o["status"] = "cancel"
        oid = secrets.token_hex(3).upper()
        orders[oid] = {"uid": uid, "days": plan["days"], "price": plan["price"], "status": "wait", "ts": time.time()}
        save_orders()
        await event.edit(order_text(oid), buttons=[[ibtn("📸 ارسال رسید", f"buy:r:{oid}".encode())],
                                                   [ibtn("🔙 پلن‌ها", b"buy"), ibtn("❌ لغو", f"buy:c:{oid}".encode())]])
        return
    o = orders.get(p[2]) if len(p) > 2 else None
    if not o or o["uid"] != uid or o["status"] != "wait":
        await event.answer("این سفارش دیگه فعال نیست.", alert=True)
        return
    if act == "r":
        pay_wait[uid] = p[2]
        await event.answer()
        await bot.send_message(uid, "📸 عکس (اسکرین‌شات) رسید واریز رو همین‌جا بفرست. لغو: /cancel", parse_mode=None)
    elif act == "c":
        o["status"] = "cancel"
        pay_wait.pop(uid, None)
        save_orders()
        await event.edit("سفارش لغو شد.", buttons=main_kb(uid))


async def receipt_received(event, uid: int):
    oid = pay_wait.pop(uid, None)
    o = orders.get(oid) if oid else None
    if not o or o["status"] != "wait":
        await event.reply("این سفارش دیگه فعال نیست. دوباره از «🛒 خرید اشتراک» شروع کن.", parse_mode=None)
        return
    o["status"] = "pending"
    save_orders()
    u = users.get(str(uid)) or {}
    sender = await event.get_sender()
    uname = f"@{sender.username}" if getattr(sender, "username", None) else "—"
    cap = (f"🧾 درخواست خرید اشتراک {oid}\n👤 {u.get('name') or getattr(sender, 'first_name', '') or '—'} ({uname})\n🆔 {uid}\n"
           f"📱 {u.get('phone') or '—'}\n⏳ {o['days']} روز\n💰 {int(o['price']):,} تومان\n"
           f"اشتراک فعلی: {sub_text(uid) if (str(uid) in users or str(uid) in subs) else 'ندارد'}")
    kb = [[ibtn("✅ تأیید", f"pay:ok:{oid}".encode()), ibtn("❌ رد", f"pay:no:{oid}".encode())]]
    sent = 0
    for aid in MAKER_ADMINS:
        try:
            await bot.send_file(aid, event.message.media, caption=cap, buttons=kb, parse_mode=None)
            sent += 1
        except Exception as e:
            print(f"ارسال رسید برای {aid}: {e}")
    if sent:
        await event.reply("✅ رسید برای مدیر ارسال شد؛ بعد از تأیید بهت خبر میدم.", parse_mode=None)
    else:
        o["status"] = "wait"
        save_orders()
        await event.reply("❌ ارسال رسید برای مدیر ناموفق بود؛ بعداً دوباره امتحان کن یا با پشتیبانی تماس بگیر.", parse_mode=None)


async def pay_cb(event, uid: int, data: str):
    if not is_admin(uid):
        await event.answer("دسترسی نداری.", alert=True)
        return
    p = data.split(":")
    o = orders.get(p[2]) if len(p) > 2 else None
    if not o or o["status"] != "pending":
        await event.answer("این درخواست قبلاً بررسی شده.", alert=True)
        try:
            await event.edit(buttons=None)
        except Exception:
            pass
        return
    tu = o["uid"]
    if p[1] == "ok":
        o["status"] = "done"
        save_orders()
        extend(tu, o["days"])
        note = f"✅ تأیید شد (توسط {uid}) — {o['days']} روز اضافه شد"
        try:
            await bot.send_message(tu, f"✅ پرداختت تأیید شد و {o['days']} روز به اشتراکت اضافه شد.\n{sub_text(tu)}", buttons=main_kb(tu))
        except Exception:
            pass
    else:
        o["status"] = "rejected"
        save_orders()
        note = f"❌ رد شد (توسط {uid})"
        try:
            await bot.send_message(tu, "❌ رسید پرداختت تأیید نشد. اگه مطمئنی واریز کردی، با پشتیبانی "
                                       + (("@" + SUPPORT.lstrip("@")) if SUPPORT else "ادمین") + " تماس بگیر.")
        except Exception:
            pass
    try:
        await event.edit((event.message.message or "") + "\n\n" + note, buttons=None, parse_mode=None)
    except Exception:
        await event.answer(note, alert=True)


def adm_pay_view():
    plans = pay_cfg.get("plans", [])
    pend = sum(1 for o in orders.values() if o["status"] == "pending")
    text = ("💳 پرداخت و پلن‌ها\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\n"
            f"💳 کارت: {fmt_card(pay_cfg.get('card')) or 'تنظیم نشده'}\n👤 به نام: {pay_cfg.get('holder') or '—'}\n"
            f"⏳ درخواست‌های در انتظار: {pend}\n\n📦 پلن‌ها:\n"
            + ("\n".join(f"• {p['days']} روز — {int(p['price']):,} تومان" for p in plans) or "هنوز پلنی تعریف نشده."))
    kb = [[ibtn("💳 تنظیم کارت", b"adm:paycard"), ibtn("➕ افزودن پلن", b"adm:payplan")]]
    for i, p in enumerate(plans):
        kb.append([ibtn(f"🗑 {p['days']} روز — {int(p['price']):,}", f"adm:paydel:{i}".encode())])
    kb.append([ibtn("🏠 پنل", b"adm:home")])
    return text, kb


# ---------------- سلف VIP (فقط با تایید مدیر) ----------------
def save_vip():
    _save(VIP_FILE, vip_state)


def vip_allowed(uid) -> bool:
    return is_admin(int(uid)) or str(uid) in vip_state["allowed"]


async def vip_request(uid: int, name: str, kind: str) -> str:
    """درخواست VIP برای مدیر. خروجی: sent | pending | fail"""
    u = str(uid)
    if u in vip_state["pending"]:
        return "pending"
    info = users.get(u) or {}
    cap = (f"💎 درخواست سلف VIP ({'ارتقای سلف موجود' if kind == 'up' else 'ساخت سلف جدید'})\n👤 {name or '—'}\n🆔 {u}\n"
           f"📱 {info.get('phone') or '—'}")
    kb = [[ibtn("✅ تأیید", f"adm:vok:{u}".encode()), ibtn("❌ رد", f"adm:vno:{u}".encode())]]
    sent = 0
    for aid in MAKER_ADMINS:
        try:
            await bot.send_message(aid, cap, buttons=kb, parse_mode=None)
            sent += 1
        except Exception as e:
            print(f"درخواست VIP برای {aid}: {e}")
    if not sent:
        return "fail"
    vip_state["pending"][u] = {"name": name or "", "ts": time.time(), "kind": kind}
    save_vip()
    return "sent"


async def apply_vip(uid, on: bool):
    u = str(uid)
    if on and u not in vip_state["allowed"]:
        vip_state["allowed"].append(u)
    if not on and u in vip_state["allowed"]:
        vip_state["allowed"].remove(u)
    vip_state["pending"].pop(u, None)
    save_vip()
    if u in users:
        users[u]["vip"] = bool(on)
        save_users()
        if is_running(int(u)):                 # با نوع جدید دوباره بالا میاد
            await stop_self(int(u))
            start_self(int(u))


def adm_vips_view():
    pend = vip_state["pending"]
    al = [a for a in vip_state["allowed"]]
    lines = [f"💎 سلف VIP\n\n⏳ درخواست‌های منتظر: {len(pend)}\n✅ مجازها: {len(al)}"]
    kb = []
    for u, v in pend.items():
        kb.append([ibtn(f"✅ {str(v.get('name') or u)[:14]}", f"adm:vok:{u}".encode()),
                   ibtn("❌ رد", f"adm:vno:{u}".encode())])
    for u in al:
        nm = (users.get(u) or {}).get("name") or u
        kb.append([ibtn(f"🚫 لغو VIP: {str(nm)[:16]}", f"adm:uv:{u}".encode())])
    kb.append([ibtn("🏠 پنل", b"adm:home")])
    return "\n".join(lines), kb


TYPE_TEXT = ("🧩 نوع سلف رو انتخاب کن:\n\n"
             "🆓 معمولی — همه‌ی قابلیت‌های میو/فارم/ماهی/ماینر/بانک/... ولی بدون ذخیره‌ی مدیای نابودشونده و بدون لاگ پیوی.\n\n"
             "💎 VIP — همه‌ی قابلیت‌های معمولی +\n"
             "• ذخیره‌ی عکس/ویدیو/ویدیو مسیجِ نابودشونده\n"
             "• لاگ پیام‌های پیوی: جدید، ویرایش‌شده و حذف‌شده (قبل و بعد)؛ قابل تنظیم برای پیام‌های ارسالی، دریافتی یا هر دو\n"
             "• ریپلای «save» روی عکس/ویدیوی گروه‌های قفل‌شده ← ذخیره توی Saved Messages\n"
             "⚠️ ساخت سلف VIP فقط با تأیید مدیر انجام میشه.")


# ---------------- اجبار عضویت ----------------
async def joined(uid: int) -> bool:
    if not FORCE_CHANNEL or is_admin(uid):
        return True
    try:
        p = await bot.get_permissions(FORCE_CHANNEL, uid)
        return p is not None
    except errors.UserNotParticipantError:
        return False
    except Exception as e:
        print(f"بررسی عضویت ناموفق (ربات باید ادمین کانال باشه): {e}")
        return True


def join_kb():
    return [[Button.url("📢 عضویت در کانال", "https://t.me/" + FORCE_CHANNEL.lstrip("@"))],
            [ibtn("✅ عضو شدم", b"chk")]]


JOIN_TEXT = "برای استفاده از ربات اول توی کانال ما عضو شو، بعد «✅ عضو شدم» رو بزن:"


# ---------------- گرفتن api از my.telegram.org ----------------
class MTError(Exception):
    pass


class MyTelegram:
    """لاگین به my.telegram.org با کدی که تلگرام به خودِ کاربر می‌فرسته و گرفتن/ساخت api_id و api_hash"""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.op.addheaders = [
            ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
            ("Origin", MT_BASE), ("Referer", MT_BASE + "/auth"), ("X-Requested-With", "XMLHttpRequest"),
            ("Accept-Language", "en-US,en;q=0.9")]

    def _req(self, path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        try:
            with self.op.open(urllib.request.Request(MT_BASE + path, data=body), timeout=25) as r:
                return r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            raise MTError(f"HTTP {e.code}: " + e.read().decode("utf-8", "ignore")[:100])
        except Exception as e:
            raise MTError(str(e)[:100])

    def send_code(self, phone: str) -> str:
        t = self._req("/auth/send_password", {"phone": phone})
        try:
            return json.loads(t)["random_hash"]
        except Exception:
            raise MTError(t.strip()[:120] or "پاسخ نامعتبر")

    def login(self, phone: str, random_hash: str, code: str):
        t = self._req("/auth/login", {"phone": phone, "random_hash": random_hash, "password": code})
        if t.strip() != "true" or not any(c.name == "stel_token" for c in self.jar):
            raise MTError(t.strip()[:120] or "کد اشتباهه")

    @staticmethod
    def parse_app(html: str):
        mi = re.search(r"api_id[^<]*</label>.*?<strong>\s*(\d{4,12})\s*</strong>", html, re.S | re.I)
        mh = re.search(r"api_hash[^<]*</label>.*?>\s*([0-9a-fA-F]{32})\s*<", html, re.S | re.I)
        if mi and mh:
            return int(mi.group(1)), mh.group(1).lower()
        return None

    def get_or_create_app(self):
        html = self._req("/apps")
        got = self.parse_app(html)
        if got:
            return got
        m = (re.search(r'<input[^>]*name="hash"[^>]*value="([^"]+)"', html)
             or re.search(r'<input[^>]*value="([^"]+)"[^>]*name="hash"', html))
        if not m:
            raise MTError("صفحه‌ی ساخت اپ پیدا نشد")
        short = "".join(random.choice(string.ascii_lowercase) for _ in range(10))
        res = self._req("/apps/create", {"hash": m.group(1), "app_title": "Meow " + short[:5], "app_shortname": short,
                                         "app_url": "", "app_platform": "android", "app_desc": ""})
        if res.strip() and "error" in res.lower():
            raise MTError(res.strip()[:120])
        got = self.parse_app(self._req("/apps"))
        if not got:
            raise MTError("ساخت اپ انجام نشد")
        return got


# ---------------- ادمین کمکی، سقف سلف، عضویت اجباری و منابع (48 تا 50) ----------------
# ادمین کمکی فقط آمار، ساخت کد و تمدید داره؛ به سشن، بکاپ، لاگ و دستور سلف کاربرها دسترسی نداره
OWNER_CFG_FILE = DATA_DIR / "owner_cfg.json"
owner_cfg: dict = {"helpers": [], "max_users": None, "force_channel": None, "ram_mb": 0, "cpu_nice": 0}


def load_owner_cfg():
    global MAX_USERS, FORCE_CHANNEL
    owner_cfg.update(_load(OWNER_CFG_FILE, {}))
    if owner_cfg["max_users"] is not None:
        MAX_USERS = int(owner_cfg["max_users"])
    if owner_cfg["force_channel"] is not None:
        FORCE_CHANNEL = owner_cfg["force_channel"]


OWNER_HELP = ("👑 دستورهای مالک:\n/addhelper <آیدی>\n/delhelper <آیدی>\n/helpers\n/maxusers <تعداد>\n"
              "/forcejoin @channel | off\n/limits <رم مگابایت، 0=بدون حد> [nice از 0 تا 19]\n/resources")
HELPER_HELP = "🧑‍💼 دستورهای ادمین کمکی:\n/hstats\n/hgen <روز>\n/hext <آیدی کاربر> <روز>"


def resources_text() -> str:
    try:
        import psutil
    except ImportError:
        return "برای آمار منابع: pip install psutil"
    lines = [f"🖥 رم سرور: {psutil.virtual_memory().percent}%  |  CPU: {psutil.cpu_percent(0.3)}%",
             f"حد رم هر سلف: {owner_cfg['ram_mb'] or 'بدون حد'}  |  nice: {owner_cfg['cpu_nice']}"]
    for u, st in list(procs.items())[:60]:
        try:
            lines.append(f"• {u}: {psutil.Process(st['proc'].pid).memory_info().rss / 1048576:.0f} MB")
        except Exception:
            pass
    return "\n".join(lines)


async def owner_commands(event, uid: int, text: str) -> bool:
    global MAX_USERS, FORCE_CHANNEL
    p = text.split()
    if not p or not p[0].startswith("/"):
        return False
    cmd = p[0].lower()
    owner, helper = is_admin(uid), uid in owner_cfg["helpers"]
    num = len(p) > 1 and p[1].isdigit()

    async def out(msg):
        await event.reply(msg, parse_mode=None)

    if cmd == "/ownerhelp" and owner:
        await out(OWNER_HELP)
    elif cmd == "/helperhelp" and (helper or owner):
        await out(HELPER_HELP)
    elif cmd in ("/addhelper", "/delhelper") and owner:
        if not num:
            await out(OWNER_HELP)
            return True
        h = int(p[1])
        if h in owner_cfg["helpers"]:
            owner_cfg["helpers"].remove(h)
        if cmd == "/addhelper":
            owner_cfg["helpers"].append(h)
        _save(OWNER_CFG_FILE, owner_cfg)
        await out("✅ انجام شد.")
    elif cmd == "/helpers" and owner:
        await out("\n".join(map(str, owner_cfg["helpers"])) or "ادمین کمکی نداری.")
    elif cmd == "/maxusers" and owner and num:
        MAX_USERS = owner_cfg["max_users"] = max(1, min(int(p[1]), 10000))
        _save(OWNER_CFG_FILE, owner_cfg)
        await out(f"✅ سقف سلف: {MAX_USERS}")
    elif cmd == "/forcejoin" and owner and len(p) == 2:
        value = "" if p[1].lower() == "off" else p[1].rstrip("/").split("/")[-1].lstrip("@")
        if value:
            try:
                await bot.get_permissions(value, "me")
            except Exception as e:
                await out(f"❌ ربات باید ادمین کانال باشه: {str(e)[:150]}")
                return True
        FORCE_CHANNEL = owner_cfg["force_channel"] = value
        _save(OWNER_CFG_FILE, owner_cfg)
        await out(f"✅ عضویت اجباری: {FORCE_CHANNEL or 'خاموش'}")
    elif cmd == "/limits" and owner and num:
        ram = int(p[1])
        owner_cfg["ram_mb"] = 0 if ram == 0 else max(120, ram)
        if len(p) > 2 and p[2].isdigit():
            owner_cfg["cpu_nice"] = min(int(p[2]), 19)
        _save(OWNER_CFG_FILE, owner_cfg)
        await out(f"✅ حد رم: {owner_cfg['ram_mb'] or 'بدون حد'} | nice: {owner_cfg['cpu_nice']} (nice بعد از ری‌استارت سلف اعمال میشه)")
    elif cmd == "/resources" and owner:
        await out(resources_text()[:3900])
    elif cmd == "/hstats" and (helper or owner):
        await out(f"👥 کاربران: {len(users)}/{MAX_USERS}\n🟢 روشن: {sum(1 for u in users if is_running(int(u)))}")
    elif cmd == "/hgen" and (helper or owner) and num:
        days = int(p[1])
        if not 1 <= days <= 90:
            await out("بین ۱ تا ۹۰ روز")
            return True
        c = new_code()
        codes[c] = days
        save_codes()
        print(f"hgen by {uid}: {days}d")
        await out(f"🎟 {c} — {days} روز")
    elif cmd == "/hext" and (helper or owner) and len(p) == 3 and p[1] in users and p[2].isdigit():
        days = int(p[2])
        if not 1 <= days <= 90 or (helper and not owner and int(p[1]) == uid):
            await out("مجاز نیست (۱ تا ۹۰ روز؛ برای خودت هم نمیشه)")
            return True
        extend(int(p[1]), days)
        print(f"hext by {uid}: {p[1]} +{days}d")
        await out("✅ تمدید شد.")
    else:
        return False
    return True


async def resource_loop():
    """اگه رم یه سلف از حد بیشتر بشه، همون پروسه ری‌استارت میشه (supervise دوباره اجراش می‌کنه)"""
    while True:
        await asyncio.sleep(60)
        limit = owner_cfg.get("ram_mb") or 0
        if not limit:
            continue
        try:
            import psutil
        except ImportError:
            continue
        for u, st in list(procs.items()):
            try:
                proc = st.get("proc")
                if proc and proc.returncode is None and psutil.Process(proc.pid).memory_info().rss > limit * 1048576:
                    print(f"[{u}] رم بیشتر از {limit}MB؛ ری‌استارت")
                    proc.terminate()
            except Exception as e:
                print(f"resource [{u}]: {e}")


# ---------------- مدیریت پروسه‌ی سلف ----------------
def is_running(uid: int) -> bool:
    st = procs.get(uid)
    return bool(st and st.get("proc") and st["proc"].returncode is None)


def kill_stale(uid: int):
    """اگه ربات سازنده کرش کرده بود و پروسه‌ی قدیمیِ این کاربر هنوز زنده‌ست، قبل از اجرای جدید می‌کشیمش"""
    pf = user_dir(uid) / "self.pid"
    try:
        pid = int(pf.read_text().strip())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "ignore")
        if os.path.basename(SELF_SCRIPT) in cmd:
            os.kill(pid, 15)
            time.sleep(1)
    except (OSError, ValueError):
        pass


async def supervise(uid: int):
    st = procs[uid]
    delay = 5
    try:
        while True:
            d = user_dir(uid)
            aid, ahash = api_of(uid)
            env = os.environ.copy()
            for k in ("MAKER_BOT_TOKEN", "MAKER_API_HASH", "MAKER_API_ID"):
                env.pop(k, None)           # سلف نیازی به اطلاعات ربات سازنده نداره
            env.update({"MOZI_HOSTED": "1", "MOZI_API_ID": str(aid), "MOZI_API_HASH": ahash,
                        "MOZI_SESSION": str(d / "self"), "MOZI_ADMINS": "", "MOZI_OPS": ",".join(str(a) for a in MAKER_ADMINS),
                        "MOZI_MENU_BOT": BOT_USERNAME, "MOZI_CMD_DIR": str(d / "cmd"),
                        "MOZI_VIP": "1" if (users.get(str(uid)) or {}).get("vip") else "0"})
            logf = d / "self.log"
            mode = "wb" if logf.exists() and logf.stat().st_size > LOG_MAX_BYTES else "ab"
            with open(logf, mode) as lf:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-u", SELF_SCRIPT, cwd=str(d), env=env,
                    stdout=lf, stderr=asyncio.subprocess.STDOUT)
                st["proc"], st["started"] = proc, time.time()
                if owner_cfg.get("cpu_nice") and hasattr(os, "setpriority"):
                    try:
                        os.setpriority(os.PRIO_PROCESS, proc.pid, int(owner_cfg["cpu_nice"]))
                    except OSError as e:
                        print(f"nice: {e}")
                (d / "self.pid").write_text(str(proc.pid))
                rc = await proc.wait()
            if st.get("stop"):
                return
            if rc == 3:       # سشن نامعتبر / خروج از اکانت
                if str(uid) in users:
                    users[str(uid)]["enabled"] = False
                    users[str(uid)]["invalid"] = True
                    save_users()
                try:
                    await bot.send_message(uid, "⚠️ سشن سلفت دیگه معتبر نیست (احتمالاً از «دستگاه‌ها» خارج شدی). "
                                                "برای ساخت دوباره: /start ← حذف سلف و خروج ← ساخت سلف", buttons=main_kb(uid))
                except Exception:
                    pass
                return
            ran = time.time() - st["started"]
            delay = 5 if ran > 300 else min(delay * 2, 120)
            print(f"[{uid}] سلف با کد {rc} خارج شد؛ {delay} ثانیه‌ی دیگه دوباره اجرا میشه")
            await asyncio.sleep(delay)
    finally:
        if procs.get(uid) is st:
            procs.pop(uid, None)


BOT_USERNAME = ""

# ---------- منوی شیشه‌ای کامل سلف (با دستور «منو» توی هر چت باز میشه) ----------
# ساختار درختی: هر دکمه‌ی روشن/خاموش وضعیت خودش رو (✅/❌) روی همون دکمه نشون میده و کنارش یه ⚙️ داره
# که زیرمنوی تنظیمات همون قابلیت رو باز می‌کنه. هیچ پیامی توی چت فرستاده/ادیت نمیشه؛ فقط خودِ منو ادیت میشه.
COLORS_FILE = DATA_DIR / "colors.json"
COLOR_SLOTS = {              # اسلات: (عنوان، رنگ پیش‌فرض)
    "on": ("✅ دکمه‌ی روشن", "green"),
    "off": ("❌ دکمه‌ی خاموش", "red"),
    "act": ("▶️ دکمه‌ی اجرا", "blue"),
    "val": ("✏️ دکمه‌ی مقدار", "blue"),
    "nav": ("📂 دکمه‌ی زیرمنو", "blue"),
    "back": ("🔙 برگشت / بستن", "default"),
}
COLOR_ORDER = ["default", "blue", "green", "red"]
COLOR_NAMES = {"default": "⚪️ پیش‌فرض", "blue": "🔵 آبی", "green": "🟢 سبز", "red": "🔴 قرمز"}
COLOR_FLAG = {"blue": "bg_primary", "green": "bg_success", "red": "bg_danger"}
btn_colors: dict = {}


def load_colors():
    global btn_colors
    d = _load(COLORS_FILE, {})
    btn_colors = {k: (d.get(k) if d.get(k) in COLOR_ORDER else v[1]) for k, v in COLOR_SLOTS.items()}


def get_color(slot: str) -> str:
    if not btn_colors:
        load_colors()
    return btn_colors.get(slot, "default")


def cbtn(text: str, data: bytes, slot: str = "nav"):
    """دکمه‌ی شیشه‌ای با رنگ اسلات (نیاز به تلگرام/Telethon جدید؛ اگه نبود ساده ساخته میشه)"""
    color = get_color(slot)
    cls = getattr(types, "KeyboardButtonStyle", None)
    if color in COLOR_FLAG and cls is not None:
        try:
            return Button(types.KeyboardButtonCallback(text=text, data=data, style=cls(**{COLOR_FLAG[color]: True})))
        except Exception:
            pass
    return Button.inline(text, data)


def ibtn(text: str, data: bytes = b""):
    """دکمه‌ی شیشه‌ایِ رنگی برای همه‌ی دکمه‌های ربات؛ رنگ از روی نوع دکمه (روشن/خاموش/برگشت/...) انتخاب میشه و از «🎨 رنگ دکمه‌ها» قابل تغییره"""
    t = (text or "").lstrip()
    if t.startswith(("🔙", "◀️", "🏠", "🔄", "✖")) or "برگشت" in t or "بعدی" in t or "قبلی" in t or "لغو" in t:
        slot = "back"
    elif t.startswith(("❌", "🗑", "⏸", "🚫", "⛔", "🔴", "➖")):
        slot = "off"
    elif t.startswith(("✅", "🟢", "➕", "▶️", "🚀", "🛒", "🎟", "💎")):
        slot = "on"
    else:
        slot = "nav"
    return cbtn(text, data, slot)


NODES: dict = {}
ITEMS: list = []
# بخش‌های راهنما: (برچسب، کلید دستور «help <کلید>»)
HELP_SECS = [("🐾 فارم", "farm"), ("🐱 میو", "meow"), ("🚨 نجات", "rescue"), ("🍖 غذا", "feed"),
             ("🎣 ماهی‌گیری", "fish"), ("⛏ ماینر", "miner"), ("🏦 بانک", "bank"), ("🏭 کارخونه", "factory"),
             ("🕐 ساعت", "clock"), ("🌙 افک", "afk"), ("🗣 کلمه", "say"), ("⏰ وظیفه", "job"),
             ("🤖 هوش", "ai"), ("🌐 ترجمه", "tr"), ("🧮 حساب", "calc"), ("🔔 اعلان", "pm"),
             ("💍 ازدواج", "marry"), ("✅ تأیید", "confirm"), ("🚔 زندان", "jail"), ("🛡 ایمنی", "safe"), ("🗑 حذف پیام", "clean"), ("💎 لاگ VIP", "log")]
HELP_IDX: dict = {}              # کلید راهنما → شماره‌ی آیتم
HELP_OF = {"marry": "marry", "marry_cfg": "marry", "meow": "farm", "farm_cfg": "farm", "meow_cfg": "meow", "fish": "fish", "miner": "miner", "factory": "factory",
           "bank": "bank", "feed": "feed", "clock": "clock", "safe": "safe", "notif": "pm", "sayjob": "say", "tools": "ai",
           "confirm": "confirm", "afk_cfg": "afk", "rescue_cfg": "rescue", "jail_cfg": "jail", "job_cfg": "job", "say_cfg": "say",
           "ai_cfg": "ai", "vip": "log"}
_help_cache: dict = {}


def split_pages(text: str, n: int = 3200) -> list:
    pages, cur = [], ""
    for ln in (text or "—").split("\n"):
        if len(cur) + len(ln) + 1 > n and cur:
            pages.append(cur.rstrip())
            cur = ""
        cur += ln + "\n"
    if cur.strip():
        pages.append(cur.rstrip())
    return pages or ["—"]


def _node(nid, title, up, rows, desc=""):
    reg = []
    for row in rows:
        r = []
        for it in row:
            k = it[0]
            if k == "t":
                d = dict(k="t", label=it[1], key=it[2], on=it[3], off=it[4])
            elif k == "a":
                d = dict(k="a", label=it[1], cmd=it[2])
            elif k == "v":
                d = dict(k="v", label=it[1], vkey=it[2], tmpl=it[3], prompt=it[4])
            elif k == "c":
                d = dict(k="c", label=it[1], key=it[2], cmd=it[3], val=it[4])
            elif k == "h":
                d = dict(k="h", label=it[1], sec=it[2])
            else:
                d = dict(k="s", label=it[1], to=it[2])
            d["node"] = nid
            ITEMS.append(d)
            r.append(len(ITEMS) - 1)
        reg.append(r)
    NODES[nid] = dict(title=title, up=up, rows=reg, desc=desc)


def _tg(label, key, cfg=None, on=None, off=None, up=None, desc=""):
    """ردیف دکمه‌ی روشن/خاموش + ⚙️ (اگه زیرمنو نداشته باشه یه زیرمنوی ساده‌ی روشن/خاموش/توضیح می‌سازه)"""
    on, off = on or f"{key} on", off or f"{key} off"
    if cfg is None:
        cfg = f"i_{key.replace(' ', '_')}"
        _node(cfg, f"⚙️ {label}", up, [[("t", label, key, on, off)]], desc)
    return [("t", label, key, on, off), ("s", "⚙️", cfg)]


def build_menu():
    ITEMS.clear()
    NODES.clear()
    _node("home", "🎛 منوی تنظیمات سلف", None, [
        [("s", "🐾 میو و فارم", "meow"), ("s", "🎣 ماهی‌گیری", "fish")],
        [("s", "⛏ ماینر", "miner"), ("s", "🏭 کارخونه", "factory")],
        [("s", "🏦 بانک", "bank"), ("s", "🍖 غذا و نجات", "feed")],
        [("s", "🕐 ساعت و افک", "clock"), ("s", "🛡 ایمنی و زندان", "safe")],
        [("s", "🔔 اعلان‌های ربات", "notif"), ("s", "🗣 کلمه و وظیفه", "sayjob")],
        [("s", "🤖 هوش و ابزار", "tools"), ("s", "📊 وضعیت‌ها", "status")],
        [("s", "💍 ازدواج و بچه", "marry"), ("s", "📖 راهنمای بخش‌ها", "help")],
        [("s", "💎 قابلیت‌های VIP", "vip"), ("s", "✨ قابلیت‌های جدید", "plus")],
    ])
    _node("plus", "✨ قابلیت‌های جدید", "home", [
        [("t", "⌨️ تایپ تدریجی", "px_typing", "تایپ روشن", "تایپ خاموش"), ("t", "🔘 حالت نقطه", "px_dot", "نقطه روشن", "نقطه خاموش")],
        [("t", "💠 ایموجی پرمیوم", "px_premium", "ایموجی روشن", "ایموجی خاموش")],
        [("c", "بولد", "px_format", "قالب بولد", "bold"), ("c", "اسپویلر", "px_format", "قالب اسپویلر", "spoiler"), ("c", "کد", "px_format", "قالب کد", "code")],
        [("c", "زیرخط", "px_format", "قالب زیرخط", "underline"), ("c", "بدون قالب", "px_format", "قالب خاموش", "off")],
        [("c", "🇬🇧 انگلیسی", "px_autotr", "مترجم انگلیسی", "en"), ("c", "🇷🇺 روسی", "px_autotr", "مترجم روسی", "ru"), ("c", "🇨🇳 چینی", "px_autotr", "مترجم چینی", "zh-CN")],
        [("c", "مترجم خاموش", "px_autotr", "مترجم خاموش", "off")],
        [("a", "💱 نرخ", "نرخ"), ("a", "📊 وضعیت", "امکانات وضعیت"), ("a", "📖 دستورها", "امکانات")],
    ], "قفل پیوی، منشی، فیلتر، سین، بکاپ و عضویت رو خودت داخل چت تایپ کن (راهنما: امکانات).")
    _node("vip", "💎 قابلیت‌های VIP", "home", [
        [("t", "📥 لاگ پیوی", "pmlog", "log on", "log off")],
        [("t", "📨 جدید", "pmlog_new", "log new on", "log new off"), ("t", "✏️ ویرایش", "pmlog_edits", "log edits on", "log edits off"), ("t", "🗑 حذف", "pmlog_dels", "log del on", "log del off")],
        [("c", "📥 دریافتی", "pmlog_dir", "log dir in", "in"), ("c", "📤 ارسالی", "pmlog_dir", "log dir out", "out"), ("c", "↔️ هر دو", "pmlog_dir", "log dir both", "both")],
        [("t", "🤖 ربات‌ها", "pmlog_bots", "log bots on", "log bots off"), ("t", "⏱ سکرت", "ttl", "ttl on", "ttl off")],
        [("v", "📡 کانال مقصد", "pm_ch", "log channel {v}", "آیدی/لینک کانال رو بفرست؛ یا off برای Saved Messages")],
        [("a", "📋 وضعیت", "log status")],
    ], "فقط توی سلف VIP کار می‌کنه. ذخیره‌ی پیام قفل‌شده: روی پیام ریپلای کن و بنویس save.")
    # --- میو و فارم ---
    _node("meow_cfg", "⚙️ میو", "meow", [
        [("a", "⏱ +5", "meow +5"), ("a", "⏱ -5", "meow -5")],
        [("v", "⏱ فاصله (دقیقه)", "meow", "meow on {v}", "فاصله‌ی میو رو برحسب دقیقه بفرست (مثلاً 5). میو همین الان با این فاصله روشن میشه.")]],
          "میو توی همون چتی که منو رو بازش کردی کار می‌کنه.")
    _node("farm_cfg", "⚙️ فارم", "meow", [
        [("a", "▶️ فارم الان", "farm now")],
        [("a", "⏱ +5", "farm +5"), ("a", "⏱ -5", "farm -5")],
        [("v", "⏱ فاصله", "farm", "farm interval {v}", "فاصله‌ی فارم رو بفرست؛ مثلاً 30 (دقیقه) یا 2h")],
        [("a", "📍 همین چت = گروه فارم", "farm chat {chat}")],
        [("v", "💬 گروه فارم", "farm_chat", "farm chat {v}", "آیدی عددی گروه فارم رو بفرست؛ مثلاً -1001234567890")],
        [("a", "🗑 حذف گروه فارم", "farm chat off")]],
          "گروه فارم رو می‌تونی همین‌جا تنظیم یا حذف کنی.")
    _node("meow", "🐱 میو و فارم", "home", [
        _tg("🐾 میو", "meow", "meow_cfg", up="meow"),
        _tg("🌾 فارم", "farm", "farm_cfg", up="meow"),
        [("a", "▶️ فارم الان", "farm now")],
    ])
    # --- ماهی‌گیری ---
    _node("fish_catch", "⚙️ ماهی‌گیری", "fish", [
        [("a", "▶️ ماهی الان", "fish catch now"), ("a", "📊 وضعیت", "fish status")],
        [("v", "⏱ فاصله (دقیقه)", "fish_int", "fish catch interval {v}", "فاصله‌ی ماهی‌گیری رو برحسب دقیقه بفرست (مثلاً 50)")],
        [("v", "🧊 سقف ماهی یخچال", "fridge", "fish catch fridge {v}", "فقط وقتی ماهی‌های یخچال کمتر از این عدده ماهی بگیره (0 = بدون محدودیت)")],
        [("v", "🔁 چک مجدد یخچالِ پر (دقیقه)", "recheck", "fish catch recheck {v}", "وقتی یخچال پره هر چند دقیقه دوباره چک بشه (حداقل ۵)")],
        [("t", "بازیابی + فروش", "fish catch recover sell", "fish catch recover sell on", "fish catch recover sell off")]])
    _node("fish_sell", "⚙️ فروش ماهی", "fish", [
        [("v", "💰 فروش بالای", "fsell", "fish sell above {v}", "ماهی پخته‌ی با ارزش مساوی/بیشتر از این عدد فروخته میشه (مثلاً 50000 یا 50k)")],
        [("v", "🍖 خوراندن زیر", "ffeed", "fish feed below {v}", "ماهی پخته‌ی با ارزش کمتر از این عدد به پیشی داده میشه (مثلاً 2000)")],
        [("a", "♾ بدون حد خوراندن", "fish feed off")]])
    _node("fish_cook", "⚙️ پخت ماهی", "fish", [
        [("c", "🍳 همه", "n_fcook", "fish cook above 0", "0"), ("c", "≥ 1k", "n_fcook", "fish cook above 1000", "1000"), ("c", "≥ 5k", "n_fcook", "fish cook above 5000", "5000")],
        [("c", "≥ 10k", "n_fcook", "fish cook above 10000", "10000"), ("c", "≥ 25k", "n_fcook", "fish cook above 25000", "25000"), ("c", "≥ 50k", "n_fcook", "fish cook above 50000", "50000")],
        [("v", "🔥 پخت بالای", "fcook", "fish cook above {v}", "فقط ماهی خام با ارزش مساوی/بیشتر از این عدد پخته بشه (0 = همه)")]],
          "فقط ماهی‌های خامِ هم‌ارزش یا گران‌تر از حد انتخابی پخته میشن؛ با «همه» همه پخته میشن.")
    _node("fish_lvl", "🏅 مسیر ماهی بر اساس سطح", "fish", [
        [("t", "🏅 مسیر بر اساس سطح", "lvl_on", "fish level on", "fish level off")],
        [("t", "👶 «بده بچه بخوره» (متاهل‌ها)", "fish child", "fish child on", "fish child off")],
        *[[("c", f"🧊 {lab}", f"lvl_{key}", f"fish level fridge {lab}", "fridge"),
           ("c", f"🍖 {lab}", f"lvl_{key}", f"fish level feed {lab}", "feed"),
           ("c", f"👶 {lab}", f"lvl_{key}", f"fish level child {lab}", "child")]
          for lab, key in (("معمولی", "معمولی"), ("کمیاب", "کمیاب"), ("حماسی", "حماسی"), ("افسانه‌ای", "افسانهای"))],
        [("a", "📋 وضعیت مسیرها", "fish level status"), ("a", "↩️ پیش‌فرض", "fish level reset")],
        [("v", "✏️ سطح دلخواه → یخچال", "lvl_v", "fish level fridge {v}", "اسم سطح (یا چند سطح با فاصله) که باید به یخچال بره")],
        [("v", "🍖 سطح دلخواه → پیشی", "lvl_v", "fish level feed {v}", "اسم سطح (یا چند سطح) که مستقیم «بده پیشی بخوره» بخوره")],
        [("v", "👶 سطح دلخواه → بچه", "lvl_v", "fish level child {v}", "اسم سطح (یا چند سطح) که مستقیم «بده بچه بخوره» بخوره")]],
          "برای هر سطح یکی رو انتخاب کن: 🧊 یخچال | 🍖 مستقیم به پیشی | 👶 مستقیم به بچه (فقط وقتی «بده بچه بخوره» روشن باشه و دکمه‌ش توی پیام باشه). اگه خوراندن نشد، ماهی می‌ره یخچال.")
    _node("fish", "🎣 ماهی‌گیری، غذا و یخچال", "home", [
        _tg("🎣 ماهی‌گیری", "fish catch", "fish_catch", up="fish"),
        [("a", "▶️ ماهی الان", "fish catch now"), ("a", "📊 وضعیت", "fish status")],
        _tg("🍽 فقط گرسنه", "fish catch hungry", up="fish", desc="ماهی‌گیری فقط وقتی پیشی گرسنه‌ست."),
        _tg("🏅 مسیر سطح ماهی", "fish level", "fish_lvl", up="fish"),
        _tg("♻️ بازیابی", "fish catch recover", up="fish", desc="اگه ماهیِ گرفته‌شده از قبل تو یخچال بود، ماهی هم‌سطح رو به پیشی میده."),
        _tg("💰 فروش ماهی", "fish sell", "fish_sell", up="fish"),
        _tg("🔥 پخت ماهی", "fish cook", "fish_cook", up="fish"),
    ])
    # --- ماینر ---
    _node("miner_cfg", "⚙️ ماینر", "miner", [
        [("c", "USDT", "miner_cur", "miner usdt", "USDT"), ("c", "TON", "miner_cur", "miner ton", "TON"), ("c", "BTC", "miner_cur", "miner btc", "BTC")],
        [("c", "ETH", "miner_cur", "miner eth", "ETH"), ("c", "SOL", "miner_cur", "miner sol", "SOL")],
        [("c", f"{p}%", "miner_pct", f"miner percent {p}", str(p)) for p in (25, 50, 75, 100)],
        [("v", "⏱ فاصله (دقیقه)", "miner_int", "miner interval {v}", "فاصله‌ی بررسی ماینر رو برحسب دقیقه بفرست (مثلاً 60)")],
        [("a", "📍 همین چت", "miner chat {chat}"), ("a", "🗑 حذف گروه", "miner chat off")],
        [("v", "💬 گروه ماینر", "m_chat", "miner chat {v}", "آیدی عددی گروه رو بفرست")]],
          "ارز و درصدی که توکن‌ها بهش تبدیل بشن. اگه گروه جدا نذاری، از گروه فارم استفاده میشه.")
    _node("miner_sell", "⚙️ فروش ارز ماینر", "miner", [
        [("a", "▶️ فروش الان", "miner sell now")],
        [("c", "USDT", "sell_cur", "miner sell usdt {sell_pct}", "usdt"), ("c", "TON", "sell_cur", "miner sell ton {sell_pct}", "ton"), ("c", "BTC", "sell_cur", "miner sell btc {sell_pct}", "btc")],
        [("c", "ETH", "sell_cur", "miner sell eth {sell_pct}", "eth"), ("c", "SOL", "sell_cur", "miner sell sol {sell_pct}", "sol")],
        [("c", f"{p}%", "sell_pct", f"miner sell {{sell_cur}} {p}", str(p)) for p in (25, 50, 75, 100)]],
          "ارز و درصدی که برای فروش انتخاب میشه.")
    _node("miner_power", "⚙️ برق ماینر", "miner", [
        [("a", "▶️ شارژ الان", "miner power now")],
        [("v", "💳 مبلغ شارژ", "charge", "miner charge {v}", "مبلغ شارژ برق (بین 100000 تا 50000000)")]])
    _node("miner", "⛏ ماینر", "home", [
        _tg("⛏ ماینر", "miner", "miner_cfg", up="miner"),
        [("a", "▶️ ماینر الان", "miner now"), ("a", "📊 وضعیت", "miner status")],
        _tg("💱 فروش ارز", "miner sell", "miner_sell", up="miner"),
        _tg("⚡ شارژ برق", "miner power", "miner_power", up="miner"),
    ])
    # --- کارخونه ---
    _node("factory_cfg", "⚙️ کارخونه", "factory", [
        [("c", f"{p}%", "f_pct", f"factory percent {p}", str(p)) for p in (25, 50, 75, 100)],
        [("v", "⏱ فاصله (دقیقه)", "f_int", "factory interval {v}", "فاصله‌ی بررسی رو برحسب دقیقه بفرست (مثلاً 60 یا 2h)")],
        [("a", "📍 همین چت", "factory chat {chat}"), ("a", "🗑 حذف گروه", "factory chat off")],
        [("v", "💬 گروه کارخونه", "f_chat", "factory chat {v}", "آیدی عددی گروه رو بفرست؛ مثلاً -1001234567890")]],
          "اگه گروه جدا نذاری، از گروه فارم استفاده میشه.")
    _node("factory_sell", "⚙️ فروش کارخونه", "factory", [
        [("v", "💰 فروش وقتی قیمت ≥", "f_sell", "factory sell above {v}", "وقتی قیمت بازار این عدد یا بیشتر بود محصول فروخته بشه")],
        [("a", "⛔ خاموش کردن فروش", "factory sell off")],
        [("v", "🧮 هزینه‌ی ساخت ≤", "f_cost", "factory cost below {v}", "فقط وقتی هزینه‌ی ساخت هر عدد این یا کمتره تولید کن")],
        [("a", "⛔ حذف حد هزینه", "factory cost off")]])
    _node("factory_make", "⚙️ تولید کارخونه", "factory", [
        [("v", "🏗 محصول اصلی", "f_make", "factory make {v}", "جای دکمه و شماره‌ی دسته رو بفرست؛ مثلاً: right 6  یا  left 5")],
        [("v", "➕ افزودن به اولویت", "f_make", "factory make add {v}", "مثلاً: left 5 — اگه اولی نشد این امتحان میشه")],
        [("a", "📋 لیست اولویت‌ها", "factory make list"), ("a", "↩️ پیش‌فرض", "factory make clear")]],
          "دسته‌ها: 1 آبنبات | 2 کیک | 3 تکنولوژی | 4 خودرو | 5 هواپیما | 6 تکنولوژی پیشرفته")
    _node("factory", "🏭 کارخونه", "home", [
        _tg("🏭 کارخونه", "factory", "factory_cfg", up="factory"),
        [("a", "▶️ الان", "factory now"), ("a", "📊 وضعیت", "factory status")],
        [("s", "🛒 فروش", "factory_sell"), ("s", "🏗 تولید", "factory_make")],
    ])
    # --- بانک ---
    _node("bank_cfg", "⚙️ بانک", "bank", [
        [("v", "💰 واریز بالای", "bank_min", "bank above {v}", "اگه میو پوینت از این عدد بیشتر بود واریز کنه")],
        [("v", "➖ حاشیه", "bank_margin", "bank margin {v}", "چقدر کمتر از موجودی واریز بشه (مثلاً 1000)")],
        [("a", "📍 همین چت", "bank chat {chat}"), ("a", "🗑 حذف گروه", "bank chat off")],
        [("v", "💬 گروه بانک", "bank_chat", "bank chat {v}", "آیدی عددی گروه رو بفرست")]],
          "اگه گروه جدا نذاری، از گروه فارم استفاده میشه.")
    _node("bank_wd", "⚙️ برداشت خودکار", "bank", [
        [("v", "💵 مبلغ برداشت", "bank_wd", "bank withdraw {v}", "مبلغ برداشت برای تولید کارخونه")],
        [("v", "➕ مبلغ اضافه", "bank_extra", "bank extra {v}", "مقدار اضافه روی مبلغ موردنیاز (مثلاً 100000)")]])
    _node("bank_tr", "⚙️ انتقال دوره‌ای", "bank", [
        [("a", "▶️ انتقال الان", "bank transfer now")],
        [("v", "💳 کارت مقصد", "bank_card", "bank transfer card {v}", "شماره‌ی کارت مقصد رو بفرست")],
        [("v", "⏱ هر چند وقت", "bank_tr", "bank transfer every {v}", "مثلاً 6h یا 1d")]])
    _node("bank", "🏦 بانک", "home", [
        _tg("🏦 بانک", "bank", "bank_cfg", up="bank"),
        [("a", "📊 وضعیت", "bank status")],
        _tg("🏧 برداشت خودکار", "bank withdraw", "bank_wd", up="bank"),
        _tg("💸 انتقال دوره‌ای", "bank transfer", "bank_tr", up="bank"),
    ])
    # --- ساعت و افک ---
    _node("clock_bio", "⚙️ ساعت بیو", "clock", [
        [("c", f"سبک {i}", "bio_style", f"clock bio style {i}", str(i)) for i in (1, 2, 3)],
        [("c", f"سبک {i}", "bio_style", f"clock bio style {i}", str(i)) for i in (4, 5)],
        [("t", "حالت معکوس", "clock bio reverse", "clock bio reverse on", "clock bio reverse off")],
        [("v", "🔤 فونت", "bio_font", "clock bio font {v}", "اسم فونت رو بفرست؛ مثلاً keycap (لیست: دکمه‌ی «لیست فونت‌ها»)")],
        [("a", "📋 لیست فونت‌ها", "clock font list")]])
    _node("clock_name", "⚙️ ساعت اسم", "clock", [
        [("v", "🔤 فونت", "name_font", "clock name font {v}", "اسم فونت رو بفرست؛ مثلاً circled")],
        [("a", "📋 لیست فونت‌ها", "clock font list")]])
    _node("afk_cfg", "⚙️ افک", "clock", [
        [("v", "💬 روشن با پیام", "afk", "afk on {v}", "پیام افک رو بفرست؛ مثلاً: خوابم")]],
          "فقط توی پیوی و یک بار به هر نفر جواب میده.")
    _node("clock", "🕐 ساعت و افک", "home", [
        _tg("🕐 ساعت بیو", "clock bio", "clock_bio", up="clock"),
        _tg("🏷 ساعت اسم", "clock name", "clock_name", up="clock"),
        _tg("🌙 افک", "afk", "afk_cfg", up="clock"),
    ])
    # --- غذا و نجات ---
    _node("feed_cfg", "⚙️ غذادهی", "feed", [
        [("a", "▶️ غذا الان", "feed now"), ("a", "🐞 دیباگ", "feed debug")],
        [("v", "⏱ فاصله چک", "feed", "feed interval {v}", "هر چند دقیقه گرسنگی چک بشه؟ مثلاً 30 یا 2h")],
        [("a", "🔁 همراه فارم", "feed interval off")],
        [("a", "📋 متن‌های گرسنگی", "feed text list"), ("a", "↩️ پیش‌فرض", "feed text reset")],
        [("a", "📏 قانون‌های عددی", "feed rules"), ("a", "🧹 پاک قانون‌ها", "feed reset")],
        [("v", "➕ قانون عددی", "feed_r", "feed {v}", "قانون عددی به شکل 12/7 بفرست (اختیاری؛ ملاک اصلی متن‌هاست)")],
        [("v", "➕ افزودن متن", "feed_t", "feed text add {v}", "متنی که ربات موقع گرسنگی می‌نویسه رو بفرست")],
        [("v", "➖ حذف متن", "feed_t", "feed text del {v}", "متنی که می‌خوای حذف بشه رو بفرست")]])
    _node("rescue_cfg", "⚙️ نجات پیشی", "feed", [
        [("v", "🔁 حداکثر کلیک", "rescue", "rescue tries {v}", "حداکثر تعداد کلیک روی هر پیام نجات (مثلاً 10)")]])
    _node("feed", "🍖 غذا و نجات", "home", [
        _tg("🍖 غذادهی", "feed", "feed_cfg", up="feed"),
        _tg("🆘 نجات پیشی", "rescue", "rescue_cfg", up="feed"),
    ])
    # --- ایمنی و اعلان ---
    _node("safe_cfg", "⚙️ ایمنی", "safe", [
        [("a", "📊 وضعیت", "safe status")],
        [("v", "⏱ فاصله دستورها", "gap", "safe gap {v}", "حداقل فاصله بین دو دستور (۱ تا ۱۲۰ ثانیه)")],
        [("v", "🎲 تصادفی", "jitter", "safe jitter {v}", "تأخیر تصادفی اضافه (۰ تا ۳۰ ثانیه)")]])
    _node("jail_cfg", "⚙️ آزادی از زندان", "safe", [
        [("a", "▶️ آزادسازی الان", "jail now"), ("a", "📊 وضعیت", "jail status")]])
    _node("safe", "🛡 ایمنی و زندان", "home", [
        _tg("🛡 محدودکننده‌ی سرعت", "safe", "safe_cfg", up="safe"),
        _tg("🚔 آزادی از زندان", "jail", "jail_cfg", up="safe"),
        [("a", "✅ تأیید خودکار", "confirm text list"), ("s", "⚙️", "confirm")],
    ])
    # --- ازدواج و بچه ---
    _node("marry_cfg", "⚙️ ازدواج میویی", "marry", [
        [("v", "⏱ فاصله (دقیقه)", "marry_int", "marry interval {v}", "هر چند دقیقه صفحه‌ی پیشی مشترک بررسی بشه (حداقل ۵)")],
        [("a", "📍 همین چت = گروه ازدواج", "marry chat {chat}"), ("a", "🗑 حذف گروه جدا", "marry chat off")],
        [("v", "💬 گروه ازدواج", "marry_chat", "marry chat {v}", "آیدی عددی گروهی که ازدواج توش بررسی بشه؛ مثلاً -1001234567890")],
        [("v", "📝 متن دستور", "marry_t", "marry text {v}", "متنی که برای باز کردن صفحه فرستاده میشه (پیش‌فرض: ازدواج میو)")]],
          "اگه گروه جدا نذاری، توی گروه فارم بررسی میشه. روی دکمه‌ی «طلاق و جدایی» هیچ‌وقت کلیک نمیشه.")
    _node("marry", "💍 ازدواج و بچه", "home", [
        _tg("💍 ازدواج میویی", "marry", "marry_cfg", up="marry"),
        [("a", "▶️ الان", "marry now"), ("a", "📊 وضعیت", "marry status")],
        _tg("🏧 برداشت میو پوینت", "marry withdraw", up="marry", desc="«ازدواج میو» ← مدیریت پیشی مشترک ← برداشت میو پوینت ها."),
        _tg("👶 غذا دادن به بچه", "marry feed", up="marry", desc="اگه شکم بچه گرسنه بود: یخچال میویی ← ماهی پخته‌ی مناسب ← «بده بچه بخوره»."),
        _tg("🎣 ماهی‌گیری ← بچه", "fish child", "fish_lvl", up="marry"),
    ])
    # --- تأیید خودکار ---
    _node("confirm", "✅ تأیید خودکار", "safe", [
        [("a", "📋 لیست عبارت‌ها", "confirm text list"), ("a", "↩️ پیش‌فرض", "confirm text reset")],
        [("v", "➕ افزودن عبارت", "c_t", "confirm text add {v}", "عبارتی که توی پیام تأیید ربات هست رو بفرست")],
        [("v", "➖ حذف عبارت", "c_t", "confirm text del {v}", "متن یا شماره‌ی عبارت توی لیست")]],
          "سلف روی صفحه‌ی «مطمئنی؟» دکمه‌ی سبز ✓ رو می‌زنه؛ اگه متن صفحه عوض شد اینجا یادش بده.")
    # --- اعلان‌ها ---
    _node("pm_bots", "🤖 رباتِ اعلان", "notif", [
        [("a", "📋 لیست رباتا", "pm bot list"), ("a", "🧹 همه‌ی رباتا", "pm bot clear")],
        [("v", "➕ افزودن ربات", "pm_b", "pm bot add {v}", "یوزرنیم، آیدی عددی یا شماره‌ی لیست؛ مثلاً @MeowieQIVBot")],
        [("v", "➖ حذف ربات", "pm_b", "pm bot del {v}", "یوزرنیم، آیدی یا شماره")],
        [("v", "♻️ جایگزینی لیست", "pm_b", "pm bot set {v}", "چند ربات با ویرگول؛ مثلاً @a, @b")]])
    _node("pm_check", "🔎 بررسی پیوی", "notif", [
        [("a", "🆕 بررسی جدید", "pm check new"), ("a", "👁 فقط نمایش", "pm check new dry")],
        [("a", "🕘 قدیمی ۵ تا", "pm check old 5"), ("a", "🕘 قدیمی ۱۰ تا", "pm check old 10")]],
          "پیام‌هایی که وقتی سلف خاموش بود اومدن رو دوباره بررسی می‌کنه.")
    _node("pm_custom", "🧩 اعلان دلخواه", "notif", [
        [("a", "📋 لیست اعلان‌ها", "pm list")],
        [("v", "➕ ساخت اعلان", "pm_c", "pm add {v}", "مثلاً: ماهی | عبارت: پخته شد، آماده شد | عمل: یخچال")],
        [("v", "🧪 تست پیام", "pm_c", "pm test {v}", "متن پیام رو بفرست تا ببینی کدوم اعلان فعال میشه")],
        [("v", "▶️ اجرای دستی", "pm_c", "pm run {v}", "اسم اعلان")],
        [("v", "🔴 خاموش", "pm_c", "pm off {v}", "اسم اعلان"), ("v", "🟢 روشن", "pm_c", "pm on {v}", "اسم اعلان")],
        [("v", "🗑 حذف", "pm_c", "pm del {v}", "اسم اعلان")]])
    _node("notif", "🔔 اعلان‌های پیوی ربات", "home", [
        _tg("🔔 کل اعلان‌ها", "pm", "pm_bots", up="notif"),
        _tg("🐟 ماهی پخته شد", "pm_cooked", up="notif", on="pm cook on", off="pm cook off", desc="ماهی پخته شد ← چک یخچال و غذا."),
        _tg("⛏ تبدیل توکن تموم شد", "pm_miner", up="notif", on="pm miner on", off="pm miner off", desc="پایان تبدیل ← فروش ارز."),
        _tg("⚡ برق تموم شد", "pm_power", up="notif", on="pm power on", off="pm power off", desc="اتمام اعتبار برق ← شارژ برق ماینر."),
        _tg("🏭 تولید تموم شد", "pm_factory", up="notif", on="pm factory on", off="pm factory off", desc="پایان تولید ← بررسی انبار و فروش."),
        [("s", "🔎 بررسی پیوی", "pm_check"), ("s", "🧩 دلخواه", "pm_custom")],
    ])
    # --- کلمه و وظیفه ---
    _node("say_cfg", "⚙️ کلمه‌ی تکراری", "sayjob", [
        [("v", "▶️ روشن کردن", "say_v", "say on {v}", "زمان + کلمه؛ مثلاً: 5m هاپ   یا   10m میو|مع|هاپ")],
        [("a", "📋 لیست چت‌ها", "say list")]],
          "زمان: s ثانیه | m دقیقه | h ساعت | d روز (حداقل ۵ ثانیه). با | چند کلمه‌ی تصادفی میشه.")
    _node("job_cfg", "⚙️ وظیفه‌ها", "sayjob", [
        [("a", "📋 لیست وظیفه‌ها", "job list")],
        [("v", "➕ ساخت وظیفه", "job_v", "job add {v}", "مثلاً: halloween | every: 3h | send: هالووین میویی | path: فروشگاه | target: گیفت | window: 2m")],
        [("v", "▶️ اجرای فوری", "job_v", "job now {v}", "اسم وظیفه")],
        [("v", "🟢 روشن", "job_v", "job on {v}", "اسم وظیفه"), ("v", "🔴 خاموش", "job_v", "job off {v}", "اسم وظیفه")],
        [("v", "🗑 حذف", "job_v", "job del {v}", "اسم وظیفه")]],
          "ارسال دستور + کلیک خودکار روی دکمه (مثل ایونت‌ها).")
    _node("sayjob", "🗣 کلمه و وظیفه", "home", [
        _tg("🗣 کلمه‌ی تکراری", "say", "say_cfg", on="say on 10m میو", off="say off", up="sayjob"),
        [("s", "⏰ وظیفه‌ها", "job_cfg")],
    ])
    # --- هوش و ابزار ---
    _node("ai_cfg", "⚙️ هوش مصنوعی", "tools", [
        [("v", "💬 بپرس", "ai_q", "ai {v}", "سوالت رو بفرست؛ جواب همین‌جا توی منو میاد")],
        [("t", "🧠 حافظه", "ai_mem", "ai memory on", "ai memory off"), ("a", "🧹 پاک کردن", "ai clear")],
        [("a", "📋 وضعیت هوش‌ها", "ai list")],
        [("v", "🔑 کلید API", "ai_k", "ai key {v}", "مثلاً: openai sk-...  (کلید رو توی پیوی ربات بفرست)")],
        [("v", "🧬 مدل", "ai_k", "ai model {v}", "مثلاً: openai gpt-4o")],
        [("v", "⭐ هوش پیش‌فرض", "ai_k", "ai default {v}", "مثلاً: claude")],
        [("v", "🎭 شخصیت", "ai_k", "ai system {v}", "دستور/شخصیت ثابت")]],
          "openai / claude / gemini / grok / deepseek / groq / mistral / openrouter / perplexity / together / ollama")
    _node("tools", "🤖 هوش و ابزار", "home", [
        [("s", "🤖 هوش مصنوعی", "ai_cfg")],
        [("v", "🌐 ترجمه", "tr_v", "tr {v}", "مثلاً: en سلام چطوری؟   یا   fa hello")],
        [("v", "🧮 ماشین‌حساب", "calc_v", "calc {v}", "مثلاً: (12.5 + 7) / 3 ^ 2")],
        [("s", "📖 راهنمای بخش‌ها", "help")],
    ], "پاکسازی پیام‌ها (clean all / delete messages) باید توی خودِ چت نوشته بشه.")
    # --- راهنما (صفحه‌به‌صفحه، هر بخش جدا) ---
    _hs = [HELP_SECS[i:i + 2] for i in range(0, len(HELP_SECS), 2)]
    _node("help", "📖 راهنمای بخش‌ها", "home",
          [[("h", lab, key) for lab, key in row] for row in _hs],
          "یه بخش رو انتخاب کن تا راهنمای کاملش (فارسی و English) صفحه‌به‌صفحه همین‌جا باز بشه.")
    # --- وضعیت‌ها ---
    _node("status", "📊 وضعیت‌ها", "home", [
        [("a", "🎣 ماهی", "fish status"), ("a", "⛏ ماینر", "miner status")],
        [("a", "🏭 کارخونه", "factory status"), ("a", "🏦 بانک", "bank status")],
        [("a", "🚔 زندان", "jail status"), ("a", "🛡 ایمنی", "safe status")],
        [("a", "💍 ازدواج", "marry status"), ("a", "👶 مسیر ماهی", "fish level status")],
        [("a", "🍖 غذادهی", "feed debug"), ("a", "🔔 اعلان‌ها", "pm list")],
        [("a", "🗣 کلمه‌ها", "say list"), ("a", "⏰ وظیفه‌ها", "job list")],
        [("a", "🤖 هوش‌ها", "ai list"), ("a", "🏓 پینگ", "ping")],
    ], "جواب هر دکمه همینجا زیر عنوان نشون داده میشه.")


# ---------------- منوی ساده (تب‌دار) ----------------
SIMPLE_TABS = [("s_game", "🐾 میویی"), ("s_prof", "❖ پروفایل"), ("s_text", "✎ متن"),
               ("s_lang", "✧ ترجمه"), ("s_tools", "⟡ ابزار"), ("s_safe", "☒ ایمنی")]
SIMPLE_HOME = SIMPLE_TABS[0][0]


def build_simple_menu():
    def t(label, key, on=None, off=None):
        return ("t", label, key, on or f"{key} on", off or f"{key} off")

    def c(label, key, cmd, val):
        return ("c", label, key, cmd, val)

    rows = {
        "s_game": [[t("میو", "meow"), t("فارم", "farm")], [t("ماهی‌گیری", "fish catch"), t("ماینر", "miner")],
                   [t("کارخونه", "factory"), t("بانک", "bank")], [t("غذا", "feed"), t("نجات", "rescue")],
                   [t("ازدواج", "marry")]],
        "s_prof": [[t("ساعت بیو", "clock bio"), t("ساعت اسم", "clock name")], [t("افک", "afk")]],
        "s_text": [[t("تایپ تدریجی", "px_typing", "تایپ روشن", "تایپ خاموش"), t("نقطه‌ای", "px_dot", "نقطه روشن", "نقطه خاموش")],
                   [t("ایموجی پرمیوم", "px_premium", "ایموجی روشن", "ایموجی خاموش")],
                   [c("بولد", "px_format", "قالب بولد", "bold"), c("اسپویلر", "px_format", "قالب اسپویلر", "spoiler")],
                   [c("کد", "px_format", "قالب کد", "code"), c("زیرخط", "px_format", "قالب زیرخط", "underline")],
                   [c("بدون قالب", "px_format", "قالب خاموش", "off")]],
        "s_lang": [[c("EN", "px_autotr", "مترجم انگلیسی", "en"), c("RU", "px_autotr", "مترجم روسی", "ru")],
                   [c("CN", "px_autotr", "مترجم چینی", "zh-CN"), c("خاموش", "px_autotr", "مترجم خاموش", "off")]],
        "s_tools": [[("a", "💱 نرخ", "نرخ"), ("a", "🏓 پینگ", "پینگ")],
                    [("a", "📊 وضعیت", "امکانات وضعیت"), ("a", "📖 دستورها", "امکانات")]],
        "s_safe": [[t("ضد زندان", "safe"), t("آزادی از زندان", "jail")], [t("اعلان‌ها", "pm")]],
    }
    for nid, label in SIMPLE_TABS:
        _node(nid, label, None, rows[nid])


def menu_style(owner: int) -> str:
    return (users.get(str(owner)) or {}).get("menu_style", "adv")


def set_menu_style(owner: int, style: str):
    if str(owner) in users and style in ("adv", "simple"):
        users[str(owner)]["menu_style"] = style
        save_users()


def home_node(owner: int) -> str:
    return SIMPLE_HOME if menu_style(owner) == "simple" else "home"


def simple_kb(owner: int, chat: int, nid: str, st=None):
    base = f"m:{owner}:{chat}"
    keys = {(ITEMS[i]["key"]) for tab, _ in SIMPLE_TABS for row in NODES[tab]["rows"] for i in row if ITEMS[i]["k"] == "t"}
    if st:
        on = sum(1 for k in keys if st.get(k))
        head = f"◈  {on} روشن   ·   {len(keys) - on} خاموش  ◈"
    else:
        head = "◈  برای دیدن وضعیت بزن  ◈"
    rows = [[cbtn(head, f"{base}:n:{nid}".encode(), "back")]]
    tabs = [cbtn(f"▸ {lab} ◂" if k == nid else lab, f"{base}:n:{k}".encode(), "on" if k == nid else "nav")
            for k, lab in SIMPLE_TABS]
    rows += [tabs[i:i + 3] for i in range(0, len(tabs), 3)]
    for row in NODES[nid]["rows"]:
        out = []
        for i in row:
            it = ITEMS[i]
            data = f"{base}:i:{i}".encode()
            if it["k"] == "a":
                out.append(cbtn(it["label"], data, "act"))
                continue
            if it["k"] == "t":
                val = (st or {}).get(it["key"])
                mark = "◌" if val is None else ("◉" if val else "○")
            else:
                val = str((st or {}).get(it["key"])).upper() == str(it["val"]).upper() if st else None
                mark = "◌" if val is None else ("◉" if val else "○")
            out.append(cbtn(f"{it['label']} {mark}", data, "on" if val else "nav"))
        rows.append(out)
    rows.append([cbtn("⚙️ تغییر به منوی پیشرفته", f"{base}:y:adv".encode(), "nav")])
    rows.append([cbtn("✕ بستن", f"{base}:x".encode(), "back")])
    return rows


build_menu()
build_simple_menu()
HELP_IDX.update({it["sec"]: i for i, it in enumerate(ITEMS) if it["k"] == "h"})



# مشخصات ویرایشگر عددی هر مقدار: steps=[قدم کوچک، قدم بزرگ] ، presets=مقدارهای آماده ، off=(متن، دستور) دکمه‌ی خاموش/بدون‌حد
NUMS = {
    "meow": dict(unit="دقیقه", icon="🐾", steps=[1, 5], min=1, max=1440, presets=[5, 10, 15, 30]),
    "farm": dict(unit="دقیقه", icon="🌾", steps=[5, 30], min=1, max=1440, presets=[15, 30, 60, 120]),
    "feed": dict(unit="دقیقه", icon="🍖", steps=[5, 30], min=1, max=1440, presets=[15, 30, 60, 120], off=("🔁 همراه فارم", "feed interval off")),
    "rescue": dict(unit="کلیک", icon="🆘", steps=[1, 5], min=1, max=50, presets=[3, 5, 10, 20]),
    "fish_int": dict(unit="دقیقه", icon="🎣", steps=[5, 10], min=1, max=600, presets=[30, 50, 60, 90]),
    "marry_int": dict(unit="دقیقه", icon="💍", steps=[5, 30], min=5, max=1440, presets=[30, 60, 120, 180]),
    "recheck": dict(unit="دقیقه", icon="🔁", steps=[5, 15], min=5, max=720, presets=[15, 30, 60, 120], off=("⛔ خاموش کردن چک", "fish catch recheck off")),
    "fridge": dict(unit="ماهی", icon="🧊", steps=[1, 5], min=0, max=100, presets=[0, 2, 5, 10], zero="بدون محدودیت"),
    "fsell": dict(unit="", icon="💰", steps=[1000, 10000], min=0, max=10 ** 9, presets=[10000, 25000, 50000, 100000]),
    "ffeed": dict(unit="", icon="🍖", steps=[500, 2000], min=0, max=10 ** 9, presets=[1000, 2000, 5000, 10000]),
    "fcook": dict(unit="", icon="🔥", steps=[1000, 5000], min=0, max=10 ** 9, presets=[0, 1000, 5000, 10000], zero="همه‌ی ماهی‌ها"),
    "miner_int": dict(unit="دقیقه", icon="⛏", steps=[5, 30], min=5, max=1440, presets=[30, 60, 120, 180]),
    "charge": dict(unit="", icon="⚡", steps=[100000, 1000000], min=100000, max=50000000, presets=[100000, 500000, 1000000, 5000000]),
    "bank_min": dict(unit="", icon="🏦", steps=[100000, 1000000], min=0, max=10 ** 10, presets=[1000000, 3000000, 5000000, 10000000]),
    "bank_margin": dict(unit="", icon="➖", steps=[100, 1000], min=0, max=10 ** 8, presets=[0, 1000, 5000, 10000]),
    "bank_wd": dict(unit="", icon="🏧", steps=[100000, 1000000], min=0, max=10 ** 10, presets=[1000000, 3100000, 5000000, 10000000]),
    "bank_extra": dict(unit="", icon="➕", steps=[10000, 100000], min=0, max=10 ** 9, presets=[0, 100000, 500000, 1000000]),
    "bank_tr": dict(unit="ساعت", suffix="h", icon="💸", steps=[1, 6], min=1, max=720, presets=[1, 6, 12, 24]),
    "f_sell": dict(unit="", icon="🛒", steps=[1, 10], min=0, max=10 ** 6, presets=[50, 70, 100, 150], off=("⛔ خاموش کردن فروش", "factory sell off")),
    "f_cost": dict(unit="", icon="🧮", steps=[1, 10], min=0, max=10 ** 6, presets=[30, 50, 100, 200], off=("⛔ بدون حد هزینه", "factory cost off")),
    "f_int": dict(unit="دقیقه", icon="🏭", steps=[5, 30], min=5, max=1440, presets=[30, 60, 120, 180]),
    "gap": dict(unit="ثانیه", icon="🛡", steps=[1, 5], min=1, max=120, presets=[4, 6, 8, 12]),
    "jitter": dict(unit="ثانیه", icon="🎲", steps=[1, 5], min=0, max=30, presets=[0, 2, 5, 10]),
}


def _fnum(n) -> str:
    if n is None:
        return "—"
    n = int(n) if float(n) == int(float(n)) else round(float(n), 2)
    return f"{n:,}"


def _short(n) -> str:
    n = float(n)
    for div, suf in ((10 ** 9, "B"), (10 ** 6, "M"), (10 ** 3, "k")):
        if n >= div and n % div == 0:
            return f"{int(n // div)}{suf}"
    return _fnum(n)


def _cmdnum(n) -> str:
    return str(int(n)) if float(n) == int(float(n)) else str(round(float(n), 2))


def editor_text(it: dict, st, note: str = "") -> str:
    sp = NUMS[it["vkey"]]
    cur = (st or {}).get("n_" + it["vkey"])
    if cur is None:
        shown = sp.get("none", "تنظیم نشده / بدون حد")
    elif cur == 0 and sp.get("zero"):
        shown = sp["zero"]
    else:
        shown = f"{_fnum(cur)} {sp['unit']}".strip()
    t = (f"{it['label']}\n"
         f"━━━━━━━━━━━━━━\n"
         f"📌 مقدار فعلی:  {shown}\n\n"
         f"➖ ➕ با دکمه‌ها کم و زیاد کن   •   ⚡ مقدارهای آماده   •   ✏️ تایپ دستی")
    if note:
        t += "\n\n💬 " + note[:1500]
    return t


def editor_kb(owner: int, chat: int, idx: int, st=None):
    it = ITEMS[idx]
    sp = NUMS[it["vkey"]]
    s1, s2 = sp["steps"]
    cur = (st or {}).get("n_" + it["vkey"])
    base = f"m:{owner}:{chat}"
    rows = [
        [cbtn(f"⏪ -{_short(s2)}", f"{base}:d:{idx}:0".encode(), "off"), cbtn(f"◀️ -{_short(s1)}", f"{base}:d:{idx}:1".encode(), "off"),
         cbtn(f"▶️ +{_short(s1)}", f"{base}:d:{idx}:2".encode(), "on"), cbtn(f"⏩ +{_short(s2)}", f"{base}:d:{idx}:3".encode(), "on")],
        [cbtn(("🔘 " if cur is not None and float(cur) == float(v) else "⚡ ") + _short(v), f"{base}:p:{idx}:{k}".encode(),
              "on" if cur is not None and float(cur) == float(v) else "act") for k, v in enumerate(sp["presets"])],
    ]
    last = [cbtn("✏️ تایپ دستی", f"{base}:w:{idx}".encode(), "val")]
    if sp.get("off"):
        last.append(cbtn(sp["off"][0], f"{base}:z:{idx}".encode(), "act"))
    rows.append(last)
    rows.append([cbtn("🔙 برگشت", f"{base}:n:{it['node']}".encode(), "back"), cbtn("✖️ بستن", f"{base}:x".encode(), "back")])
    return rows


def _item_btn(owner: int, chat: int, idx: int, st):
    it = ITEMS[idx]
    k, lab = it["k"], it["label"]
    if k == "t":
        on = (st or {}).get(it["key"])
        mark = "⚪️" if on is None else ("🟢" if on else "🔴")
        return cbtn(f"{mark} {lab}", f"m:{owner}:{chat}:i:{idx}".encode(), "act" if on is None else ("on" if on else "off"))
    if k == "a":
        return cbtn(lab, f"m:{owner}:{chat}:i:{idx}".encode(), "act")
    if k == "v":
        v = (st or {}).get("v_" + it["vkey"])
        kd = "e" if it["vkey"] in NUMS else "i"
        return cbtn(f"{lab}: {v}" if v not in (None, "") else lab, f"m:{owner}:{chat}:{kd}:{idx}".encode(), "val")
    if k == "c":
        sel = str((st or {}).get(it["key"])).upper() == str(it["val"]).upper()
        return cbtn(("✅ " if sel else "") + lab, f"m:{owner}:{chat}:i:{idx}".encode(), "on" if sel else "val")
    if k == "h":
        return cbtn(lab, f"m:{owner}:{chat}:H:{idx}:0".encode(), "nav")
    return cbtn(lab, f"m:{owner}:{chat}:n:{it['to']}".encode(), "nav")


def node_kb(owner: int, chat: int, nid: str, st=None):
    if nid.startswith("s_"):
        return simple_kb(owner, chat, nid, st)
    n = NODES[nid]
    rows = [[_item_btn(owner, chat, i, st) for i in row] for row in n["rows"]]
    nav = []
    if n["up"]:
        nav.append(cbtn("◀️ برگشت", f"m:{owner}:{chat}:n:{n['up']}".encode(), "back"))
        if n["up"] != "home":
            nav.append(cbtn("🏠", f"m:{owner}:{chat}:n:home".encode(), "back"))
    if nid in HELP_OF and HELP_OF[nid] in HELP_IDX:
        nav.append(cbtn("❓", f"m:{owner}:{chat}:H:{HELP_IDX[HELP_OF[nid]]}:0:{nid}".encode(), "back"))
    nav.append(cbtn("🔄 بروز", f"m:{owner}:{chat}:n:{nid}".encode(), "back"))
    nav.append(cbtn("✖️", f"m:{owner}:{chat}:x".encode(), "back"))
    if nid == "home":
        rows.append([cbtn("⚙️ تغییر به منوی ساده", f"m:{owner}:{chat}:y:simple".encode(), "nav")])
    rows.append(nav)
    return rows


DASH = [("🐾", "meow"), ("🌾", "farm"), ("🎣", "fish catch"), ("⛏", "miner"), ("🏭", "factory"), ("🏦", "bank"),
        ("🍖", "feed"), ("🆘", "rescue"), ("🕐", "clock bio"), ("🌙", "afk"), ("🛡", "safe"), ("🚔", "jail")]
LINE = "▬▬▬▬▬▬▬▬▬▬▬▬▬▬"


def node_text(nid: str, note: str = "", st=None) -> str:
    n = NODES[nid]
    if nid.startswith("s_"):
        t = f"✦ 𝓝𝓪𝓳𝓲 𝓢𝓮𝓵𝓯 ✦\n{LINE}\n{n['title']}\n◉ روشن  ○ خاموش"
        return t + ("\n" + LINE + "\n💬 " + note[:3000] if note else "")
    t = f"✦ {n['title']} ✦\n{LINE}"
    if nid == "home" and st:
        cells = [f"{ic}{'🟢' if st.get(k) else '🔴'}" for ic, k in DASH]
        t += "\n" + "\n".join("   ".join(cells[i:i + 4]) for i in range(0, len(cells), 4)) + "\n" + LINE
    if n["desc"]:
        t += "\n" + n["desc"]
    if nid == "home":
        t += "\n🎯 یه بخش رو انتخاب کن" if not st else "\n🎯 یه بخش رو انتخاب کن  •  🟢 روشن  🔴 خاموش"
    else:
        t += "\n🟢 روشن  🔴 خاموش  ⚙️ تنظیمات  •  👆 بزن تا عوض بشه"
    if note:
        t += "\n" + LINE + "\n💬 " + note[:3000]
    return t


def menu_home_kb(owner: int, chat: int):
    return node_kb(owner, chat, home_node(owner), None)


MENU_TEXT = node_text("home")
menu_wait: dict = {}            # {آیدی صاحب: {...}} وقتی منتظر مقدار تایپی برای یه دکمه‌ایم
call_locks: dict = {}


async def self_call(owner: int, chat: int, cmd: str = "__state__", timeout: float = 15.0):
    """جاب رو برای سلف می‌ذاره و جواب بی‌صدا + وضعیت تازه رو برمی‌گردونه (None = سلف روشن نیست/جواب نیومد)"""
    st = procs.get(owner)
    if not st or not st.get("proc") or st["proc"].returncode is not None:
        return None
    lock = call_locks.setdefault(owner, asyncio.Lock())
    async with lock:
        d = user_dir(owner)
        (d / "cmd").mkdir(exist_ok=True)
        (d / "res").mkdir(exist_ok=True)
        jid = str(time.time_ns())
        tmp = d / f"{jid}.job"
        tmp.write_text(json.dumps({"id": jid, "chat": chat, "cmd": cmd}), encoding="utf-8")
        os.replace(tmp, d / "cmd" / f"{jid}.json")
        resf = d / "res" / f"{jid}.json"
        t0 = time.time()
        while time.time() - t0 < timeout:
            if resf.exists():
                try:
                    data = json.loads(resf.read_text(encoding="utf-8"))
                    resf.unlink(missing_ok=True)
                    return data
                except (OSError, ValueError):
                    pass
            await asyncio.sleep(0.2)
    return None


@bot.on(events.InlineQuery)
async def on_inline(event):
    uid = event.sender_id
    q = (event.text or "").strip().split()
    if len(q) != 2 or q[0] != "menu" or str(uid) not in users:
        await event.answer([], cache_time=1, private=True)
        return
    try:
        chat = int(q[1])
    except ValueError:
        await event.answer([], cache_time=1, private=True)
        return
    r = event.builder.article("🎛 منوی سلف", text=node_text(home_node(uid)), buttons=menu_home_kb(uid, chat))
    await event.answer([r], cache_time=1, private=True)


async def menu_show(event, owner: int, chat: int, nid: str, st, note: str = ""):
    try:
        await event.edit(node_text(nid, note, st), buttons=node_kb(owner, chat, nid, st), parse_mode=None)
    except errors.MessageNotModifiedError:
        pass
    except Exception as e:
        print(f"منو: {e}")


async def menu_cb(event, uid: int, data: str):
    try:
        _m, owner, chat, kind, *rest = data.split(":")
        owner, chat = int(owner), int(chat)
    except ValueError:
        await event.answer("نامعتبر", alert=True)
        return
    if uid != owner and not is_admin(uid):
        await event.answer("این منو برای صاحب سلفه 🔒", alert=True)
        return
    if kind == "x":
        menu_wait.pop(uid, None)
        await event.edit("منو بسته شد.", buttons=None)
        return
    if kind == "h":
        kind, rest = "n", ["home"]
    if kind == "y" and rest and rest[0] in ("adv", "simple"):
        if uid != owner:
            await event.answer("نوع منو رو فقط صاحب سلف عوض می‌کنه 🔒", alert=True)
            return
        menu_wait.pop(uid, None)
        set_menu_style(owner, rest[0])
        r = await self_call(owner, chat, timeout=6)
        await menu_show(event, owner, chat, home_node(owner), r["state"] if r else None)
        return
    if kind == "n" and rest and rest[0] == "home":
        rest = [home_node(owner)]
    if kind == "H" and len(rest) >= 2 and rest[0].isdigit() and rest[1].isdigit() and int(rest[0]) < len(ITEMS) and ITEMS[int(rest[0])]["k"] == "h":
        idx, page = int(rest[0]), int(rest[1])
        back = rest[2] if len(rest) > 2 and rest[2] in NODES else "help"
        key = ITEMS[idx]["sec"]
        if key not in _help_cache:
            r = await self_call(owner, chat, "help " + key)
            if r is None:
                await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
                return
            _help_cache[key] = split_pages(r.get("reply") or "—")
        pages = _help_cache[key]
        page = max(0, min(page, len(pages) - 1))
        base = f"m:{owner}:{chat}:H:{idx}"
        sfx = f":{back}" if back != "help" else ""
        kb = []
        if len(pages) > 1:
            kb.append([cbtn("◀️ قبلی", f"{base}:{max(page - 1, 0)}{sfx}".encode(), "nav"),
                       cbtn(f"📄 {page + 1}/{len(pages)}", f"{base}:{page}{sfx}".encode(), "back"),
                       cbtn("بعدی ▶️", f"{base}:{min(page + 1, len(pages) - 1)}{sfx}".encode(), "nav")])
        kb.append([cbtn("◀️ " + ("فهرست راهنما" if back == "help" else "برگشت"), f"m:{owner}:{chat}:n:{back}".encode(), "back"),
                   cbtn("🏠", f"m:{owner}:{chat}:n:home".encode(), "back"), cbtn("✖️", f"m:{owner}:{chat}:x".encode(), "back")])
        try:
            await event.edit(pages[page], buttons=kb, parse_mode=None)
        except errors.MessageNotModifiedError:
            pass
        except Exception as e:
            print(f"راهنما: {e}")
        return
    if kind == "n" and rest and rest[0] in NODES:
        nid = rest[0]
        menu_wait.pop(uid, None)
        if nid == "home":
            r = await self_call(owner, chat, timeout=6)
            await menu_show(event, owner, chat, "home", r["state"] if r else None)
            return
        r = await self_call(owner, chat)
        if r is None:
            await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
            return
        await menu_show(event, owner, chat, nid, r["state"])
        return
    if kind == "i" and rest and rest[0].isdigit() and int(rest[0]) < len(ITEMS):
        it = ITEMS[int(rest[0])]
        nid = it["node"]
        if it["k"] == "s":
            await menu_cb(event, uid, f"m:{owner}:{chat}:n:{it['to']}")
            return
        if it["k"] == "v":
            await start_wait(event, uid, owner, chat, it)
            return
        # دکمه‌ی روشن/خاموش یا اجرا یا انتخاب: بی‌صدا اجرا میشه و همون پیام منو ادیت میشه
        if it["k"] == "t":
            r0 = await self_call(owner, chat)
            if r0 is None:
                await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
                return
            cur = r0["state"].get(it["key"])
            cmd = it["off"] if cur else it["on"]
        else:
            cmd = it["cmd"].replace("{chat}", str(chat))
            if "{" in cmd:
                r0 = await self_call(owner, chat)
                if r0 is None:
                    await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
                    return
                for k_, v_ in r0["state"].items():
                    cmd = cmd.replace("{" + k_ + "}", str(v_))
        r = await self_call(owner, chat, cmd)
        if r is None:
            await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
            return
        note = r.get("reply") or "✅ انجام شد"
        await menu_show(event, owner, chat, nid, r["state"], note)
        try:
            await event.answer(note.replace("\n", " ")[:180])
        except Exception:
            pass
        return
    if kind in ("e", "d", "p", "z", "w") and rest and rest[0].isdigit() and int(rest[0]) < len(ITEMS):
        idx = int(rest[0])
        it = ITEMS[idx]
        if it["k"] != "v" or it["vkey"] not in NUMS:
            await event.answer("نامعتبر", alert=True)
            return
        sp = NUMS[it["vkey"]]
        r0 = await self_call(owner, chat)
        if r0 is None:
            await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
            return
        st0 = r0["state"]

        async def edit_ed(st, note=""):
            try:
                await event.edit(editor_text(it, st, note), buttons=editor_kb(owner, chat, idx, st), parse_mode=None)
            except errors.MessageNotModifiedError:
                pass
            except Exception as e:
                print(f"ویرایشگر: {e}")

        if kind == "e":
            await edit_ed(st0)
            return
        if kind == "w":
            await start_wait(event, uid, owner, chat, it)
            return
        cmd = None
        if kind == "z":
            cmd = sp["off"][1] if sp.get("off") else None
        elif kind == "p" and len(rest) > 1 and rest[1].isdigit() and int(rest[1]) < len(sp["presets"]):
            cmd = it["tmpl"].replace("{v}", _cmdnum(sp["presets"][int(rest[1])]) + sp.get("suffix", ""))
        elif kind == "d" and len(rest) > 1 and rest[1].isdigit() and int(rest[1]) < 4:
            s1, s2 = sp["steps"]
            delta = (-s2, -s1, s1, s2)[int(rest[1])]
            cur = st0.get("n_" + it["vkey"])
            if cur is None:
                cur = sp["presets"][0] if delta > 0 else sp["min"]
            new = max(sp["min"], min(sp["max"], float(cur) + delta))
            if float(new) == float(cur) and st0.get("n_" + it["vkey"]) is not None:
                await event.answer("به حد رسید ⛔")
                return
            cmd = it["tmpl"].replace("{v}", _cmdnum(new) + sp.get("suffix", ""))
        if not cmd:
            await event.answer("نامعتبر", alert=True)
            return
        r = await self_call(owner, chat, cmd)
        if r is None:
            await event.answer("سلفت الان روشن نیست یا جواب نداد ❌", alert=True)
            return
        note = r.get("reply") or "✅ انجام شد"
        await edit_ed(r["state"], note)
        try:
            await event.answer(note.replace("\n", " ")[:120])
        except Exception:
            pass
        return
    await event.answer("نامعتبر", alert=True)


async def start_wait(event, uid: int, owner: int, chat: int, it: dict):
    """مقدار متنی: منو به حالت انتظار میره و ربات توی پیوی مقدار رو می‌گیره (فقط برای مقدارهای متنی/دستی)"""
    st = procs.get(owner)
    if not st or not st.get("proc") or st["proc"].returncode is not None:
        await event.answer("سلف روشن نیست ❌", alert=True)
        return
    q = event.query
    ref = (q.peer, q.msg_id) if getattr(q, "peer", None) is not None else q.msg_id
    menu_wait[uid] = {"owner": owner, "chat": chat, "tmpl": it["tmpl"], "node": it["node"], "ref": ref,
                      "label": it["label"], "t": time.time()}
    try:
        await bot.send_message(uid, f"✏️ {it['label']}\n{it['prompt']}\n\n📩 مقدار رو همین‌جا بفرست (لغو: /cancel)")
    except Exception:
        menu_wait.pop(uid, None)
        await event.answer("اول توی پیوی ربات /start بزن بعد دوباره امتحان کن", alert=True)
        return
    try:
        await event.edit(f"✏️ {it['label']}\n━━━━━━━━━━━━━━\n⏳ منتظر مقدار تو هستم...\n📩 مقدار رو توی پیوی ربات بفرست؛ بعدش همین منو خودکار بروز میشه.",
                         buttons=[[cbtn("🔙 لغو و برگشت", f"m:{owner}:{chat}:n:{it['node']}".encode(), "back")]], parse_mode=None)
    except Exception:
        pass
    await event.answer("📩 منتظر مقدار تو هستم")


async def menu_value_input(event, uid: int, text: str) -> bool:
    """مقدار تایپی کاربر برای دکمه‌ی «مقدار» رو می‌گیره، بی‌صدا اجرا می‌کنه و منو رو ادیت می‌کنه"""
    w = menu_wait.get(uid)
    if not w:
        return False
    if time.time() - w["t"] > 600:
        menu_wait.pop(uid, None)
        return False
    menu_wait.pop(uid, None)
    val = " ".join(text.split())[:200]
    cmd = w["tmpl"].replace("{v}", val)
    owner = w["owner"]
    cmd = cmd.replace("{chat}", str(w["chat"]))
    r = await self_call(owner, w["chat"], cmd)
    if r is None:
        await event.reply("سلف روشن نیست یا جواب نداد ❌")
        return True
    note = r.get("reply") or "✅ انجام شد"
    try:
        kw = dict(buttons=node_kb(owner, w["chat"], w["node"], r["state"]), parse_mode=None)
        if isinstance(w["ref"], tuple):
            await bot.edit_message(w["ref"][0], w["ref"][1], node_text(w["node"], note, r["state"]), **kw)
        else:
            await bot.edit_message(w["ref"], node_text(w["node"], note, r["state"]), **kw)
    except errors.MessageNotModifiedError:
        pass
    except Exception as e:
        print(f"منو (ادیت): {e}")
    await event.reply(f"✅ ثبت شد؛ منو بروز شد.\n{note[:300]}")
    return True


# ---- پنل رنگ دکمه‌ها (مدیر) ----
def adm_col_view():
    text = ("🎨 رنگ دکمه‌های منوی شیشه‌ای\n\nروی هر ردیف بزن تا رنگش بچرخه (پیش‌فرض ← آبی ← سبز ← قرمز).\n"
            "رنگ روی دکمه‌ی همین ردیف‌ها نمایش زنده داره و برای همه‌ی کاربرها اعمال میشه.\n"
            "اگه رنگ‌ها دیده نشد، Telethon رو آپدیت کن: pip install -U telethon")
    kb = []
    for slot, (title, _d) in COLOR_SLOTS.items():
        kb.append([cbtn(f"{title} — {COLOR_NAMES[get_color(slot)]}", f"adm:col:{slot}".encode(), slot)])
    kb.append([ibtn("↩️ بازگردانی پیش‌فرض", b"adm:colreset")])
    kb.append([ibtn("🏠 پنل", b"adm:home")])
    return text, kb


def cycle_color(slot: str):
    if slot not in COLOR_SLOTS:
        return
    cur = get_color(slot)
    btn_colors[slot] = COLOR_ORDER[(COLOR_ORDER.index(cur) + 1) % len(COLOR_ORDER)]
    _save(COLORS_FILE, btn_colors)


def reset_colors():
    global btn_colors
    btn_colors = {k: v[1] for k, v in COLOR_SLOTS.items()}
    _save(COLORS_FILE, btn_colors)


def start_self(uid: int):
    if uid in procs and procs[uid].get("task") and not procs[uid]["task"].done():
        return
    kill_stale(uid)
    st = {"stop": False, "proc": None, "started": time.time()}
    procs[uid] = st
    st["task"] = asyncio.create_task(supervise(uid))


async def stop_self(uid: int):
    st = procs.get(uid)
    if not st:
        return
    st["stop"] = True
    proc = st.get("proc")
    if proc and proc.returncode is None:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 10)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
    t = st.get("task")
    if t:
        try:
            await asyncio.wait_for(t, 5)
        except Exception:
            pass
    procs.pop(uid, None)


async def stop_all():
    for uid in list(procs):
        await stop_self(uid)


# ---------------- دکمه‌ها ----------------
def main_kb(uid: int):
    if str(uid) in users:
        run = is_running(uid)
        rows = [[ibtn("📊 وضعیت", b"status"), ibtn("⏸ خاموش" if run else "▶️ روشن", b"toggle")],
                [ibtn("📖 راهنما", b"help"), ibtn("📜 لاگ", b"log")],
                [ibtn("🛒 خرید اشتراک", b"buy"), ibtn("🎟 تمدید با کد", b"redeem")],
                [ibtn("💎 سلف VIP ✅" if users[str(uid)].get("vip") else "💎 ارتقا به VIP", b"vip:up" if not users[str(uid)].get("vip") else b"vip:info")],
                [ibtn("🎛 نوع منو: " + ("ساده" if menu_style(uid) == "simple" else "پیشرفته"), b"mstyle")],
                [ibtn("🗑 حذف سلف و خروج", b"del")]]
    else:
        rows = [[ibtn("➕ ساخت سلف", b"create"), ibtn("💎 VIP چیه؟", b"vip:info")],
                [ibtn("🛒 خرید اشتراک", b"buy"), ibtn("🎟 کد اشتراک", b"redeem")]]
    if is_admin(uid):
        rows.append([ibtn("👑 پنل مدیریت", b"adm:home")])
    return rows


# ---- دکمه‌های پایینِ خودِ ربات (کنار «ارسال شماره‌ی من») ؛ هر کدوم یه زیرمنوی شیشه‌ای باز می‌کنه ----
BTN_PHONE = "📱 ارسال شماره‌ی من"
BTN_SELF = "🛠 ساخت / مدیریت سلف"
BTN_CODE = "🎟 کد اشتراک"
BTN_HELPK = "📖 راهنما"
BTN_ADMINK = "👑 پنل مدیریت"
REPLY_LABELS = (BTN_SELF, BTN_CODE, BTN_HELPK, BTN_ADMINK)


def reply_kb(uid: int):
    rows = [[Button.request_phone(BTN_PHONE, resize=True, single_use=False), Button.text(BTN_SELF)],
            [Button.text(BTN_CODE), Button.text(BTN_HELPK)]]
    if is_admin(uid):
        rows.append([Button.text(BTN_ADMINK)])
    return rows


SUB_CLOSE = [ibtn("✖️ بستن", b"sub:x")]


def self_sub_view(uid: int):
    """زیرمنوی «ساخت / مدیریت سلف» (شیشه‌ای)"""
    if str(uid) in users:
        return status_text(uid), main_kb(uid) + [SUB_CLOSE]
    text = ("➕ ساخت سلف\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\n"
            "مراحل: 📱 شماره ← 🔑 api_id و api_hash ← 💬 کد تلگرام ← 🔐 رمز دومرحله‌ای (اگه داری)\n"
            + (f"🎁 {TRIAL_DAYS} روز اشتراک رایگان برای شروع.\n" if TRIAL_DAYS > 0 else "")
            + "\nبرای شروع روی «🚀 شروع ساخت سلف» بزن.")
    return text, [[ibtn("🚀 شروع ساخت سلف", b"create")], SUB_CLOSE]


def code_sub_view(uid: int):
    has = str(uid) in users
    text = f"🎟 کد اشتراک\n▬▬▬▬▬▬▬▬▬▬▬▬▬▬\nاشتراک فعلی: {sub_text(uid) if (has or str(uid) in subs) else 'نداری'}"
    rows = [[ibtn("🛒 خرید اشتراک", b"buy")], [ibtn("🎟 وارد کردن کد", b"redeem")]]
    if has:
        rows.append([ibtn("📊 وضعیت اشتراک", b"status")])
    return text, rows + [SUB_CLOSE]


async def open_reply_menu(uid: int, label: str):
    """وقتی کاربر یکی از دکمه‌های پایین رو می‌زنه، زیرمنوی شیشه‌ایش رو می‌فرسته"""
    if not await joined(uid):
        await bot.send_message(uid, JOIN_TEXT, buttons=join_kb())
        return
    redeeming.discard(uid)
    admin_wait.pop(uid, None)
    menu_wait.pop(uid, None)
    pay_wait.pop(uid, None)
    if uid in logins:
        await drop_login(uid)
    if label == BTN_SELF:
        t, kb = self_sub_view(uid)
    elif label == BTN_CODE:
        t, kb = code_sub_view(uid)
    elif label == BTN_HELPK:
        t, kb = HELP_USER, [SUB_CLOSE]
    elif label == BTN_ADMINK and is_admin(uid):
        t, kb = adm_home_view()
    else:
        return
    await bot.send_message(uid, t, buttons=kb, parse_mode=None)


def api_choice_kb():
    return [[ibtn("🤖 دریافت خودکار api (پیشنهادی)", b"api:auto")],
            [ibtn("✍️ ارسال دستی api_id و api_hash", b"api:manual")],
            [ibtn("❌ انصراف", b"cancel")]]


def keypad(code: str, length: int):
    shown = " ".join(list(code) + ["•"] * (length - len(code)))
    rows = [[ibtn(str(d), f"k:{d}".encode()) for d in grp] for grp in ((1, 2, 3), (4, 5, 6), (7, 8, 9))]
    rows.append([ibtn("⌫", b"k:del"), ibtn("0", b"k:0"), ibtn("✅", b"k:ok")])
    rows.append([ibtn("❌ انصراف", b"cancel")])
    return shown, rows


def status_text(uid: int) -> str:
    u = users.get(str(uid))
    if not u:
        return "هنوز سلفی نساخته‌ای."
    if is_running(uid):
        s = f"🟢 روشن (از {fmt_dur(time.time() - procs[uid]['started'])} پیش)"
    elif u.get("invalid"):
        s = "🔴 خاموش — سشن نامعتبر شده، دوباره بساز"
    elif is_expired(uid):
        s = "🔴 خاموش — اشتراکت تموم شده"
    else:
        s = "🔴 خاموش"
    return (f"📊 وضعیت سلف\n{s}\nنوع: {'💎 VIP' if u.get('vip') else '🆓 معمولی'}\nاکانت: {u.get('name', '—')}\nاشتراک: {sub_text(uid)}\n"
            f"ساخته شده: {time.strftime('%Y-%m-%d %H:%M', time.localtime(u.get('created', 0)))}")


# ---------------- لاگین ----------------
def norm_phone(s: str):
    d = re.sub(r"[^\d+]", "", (s or "").translate(_FA))
    if d.startswith("+"):
        digits = d[1:]
    elif d.startswith("00"):
        digits = d[2:]
    elif d.startswith("09") and len(d) == 11:
        digits = "98" + d[1:]
    else:
        digits = d
    return "+" + digits if digits.isdigit() and 8 <= len(digits) <= 15 else None


def parse_api(text: str, L: dict):
    """api_id و api_hash رو از متن (به هر ترتیب و در یک یا چند پیام) درمیاره"""
    t = text.translate(_FA)
    mh = re.search(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])", t)
    if mh:
        L["api_hash"] = mh.group(0).lower()
        t = t.replace(mh.group(0), " ")
    mi = re.search(r"(?<![0-9a-zA-Z])\d{4,12}(?![0-9a-zA-Z])", t)
    if mi:
        L["api_id"] = int(mi.group(0))


async def drop_login(uid: int, remove_session: bool = True):
    L = logins.pop(uid, None)
    if L and L.get("client"):
        try:
            await L["client"].disconnect()
        except Exception:
            pass
    if remove_session and str(uid) not in users:
        wipe_session_files(uid)


async def send_login_code(uid: int):
    L = logins[uid]
    d = user_dir(uid)
    wipe_session_files(uid)
    c = TelegramClient(str(d / "self"), int(L["api_id"]), L["api_hash"])
    await c.connect()
    try:
        sent = await c.send_code_request(L["phone"])
    except Exception:
        await c.disconnect()
        raise
    length = getattr(getattr(sent, "type", None), "length", None) or 5
    L.update(stage="code", client=c, hash=sent.phone_code_hash, code="", len=int(length), ts=time.time(), busy=False, tries=0)
    shown, kb = keypad("", L["len"])
    m = await bot.send_message(uid, "📩 کد تلگرامی که برات اومد رو با این دکمه‌ها وارد کن "
                                    "(از دکمه‌ها استفاده کن، نه تایپ؛ تلگرام کدِ تایپ‌شده رو باطل می‌کنه):\n\n" + shown, buttons=kb)
    L["msg"] = m.id


_ERR = [
    (errors.PhoneNumberInvalidError, "شماره نامعتبره؛ با کد کشور بنویس (مثلاً +989123456789)."),
    (errors.PhoneNumberBannedError, "این شماره توسط تلگرام مسدود شده."),
    (errors.PhoneNumberFloodError, "تلگرام موقتاً محدودت کرده؛ بعداً امتحان کن."),
]


async def begin_telethon(uid: int):
    """بعد از داشتن api: ارسال کد ورود تلگرام"""
    L = logins.get(uid)
    if not L:
        return
    await bot.send_message(uid, "⏳ در حال ارسال کد ورود تلگرام ...", buttons=reply_kb(uid))
    try:
        await send_login_code(uid)
    except errors.ApiIdInvalidError:
        L.update(stage="api_choice", api_id=None, api_hash=None)
        await bot.send_message(uid, "❌ api_id / api_hash نامعتبره. دوباره امتحان کن:", buttons=api_choice_kb())
    except Exception as e:
        await drop_login(uid)
        msg = next((m for cls, m in _ERR if isinstance(e, cls)), None)
        if isinstance(e, errors.FloodWaitError):
            msg = f"⏳ تلگرام گفت {e.seconds} ثانیه صبر کن."
        await bot.send_message(uid, "❌ " + (msg or f"ارسال کد ناموفق بود: {str(e)[:150]}"), buttons=main_kb(uid))


async def finish_login(uid: int):
    L = logins.get(uid)
    c = L["client"]
    me = await c.get_me()
    await c.disconnect()
    aid, ahash = L["api_id"], L["api_hash"]
    logins.pop(uid, None)
    try:
        os.chmod(user_dir(uid) / "self.session", 0o600)
    except OSError:
        pass
    name = " ".join(x for x in (getattr(me, "first_name", None), getattr(me, "last_name", None)) if x) or str(getattr(me, "id", ""))
    users[str(uid)] = {"name": name, "created": time.time(), "enabled": True, "invalid": False, "phone": L.get("phone", ""),
                       "api_id": int(aid), "api_hash": ahash, "warned": False, "expired": False,
                       "vip": bool(L.get("vip")) and vip_allowed(uid)}
    save_users()
    if str(uid) not in subs:                       # تریال فقط یک بار برای هر کاربر
        subs[str(uid)] = time.time() + TRIAL_DAYS * 86400 if TRIAL_DAYS > 0 else 0
        save_subs()
    if is_expired(uid):
        users[str(uid)].update(enabled=False, expired=True)
        save_users()
        await bot.send_message(uid, f"✅ ورود انجام شد ولی اشتراکت تموم شده، پس سلف روشن نشد.\n{renew_hint()}", buttons=main_kb(uid))
        return
    start_self(uid)
    await bot.send_message(uid, f"✅ سلف ساخته شد و روشن شد!\nاکانت: {name}\nاشتراک: {sub_text(uid)}\n\n" + HELP_USER, buttons=main_kb(uid))


async def submit_code(uid: int):
    L = logins.get(uid)
    if not L or L["busy"] or L["stage"] != "code":
        return
    L["busy"] = True
    c = L["client"]
    try:
        await c.sign_in(L["phone"], L["code"], phone_code_hash=L["hash"])
    except errors.SessionPasswordNeededError:
        L["stage"] = "password"
        await bot.send_message(uid, "🔐 رمز دومرحله‌ای (Two-Step Verification) داری. رمزت رو بفرست؛ پیامت همون لحظه پاک میشه و ذخیره نمیشه.")
        return
    except (errors.PhoneCodeInvalidError, errors.PhoneCodeEmptyError):
        L["code"] = ""
        shown, kb = keypad("", L["len"])
        await bot.edit_message(uid, L["msg"], "❌ کد اشتباه بود. دوباره وارد کن:\n\n" + shown, buttons=kb)
        return
    except errors.PhoneCodeExpiredError:
        await drop_login(uid)
        await bot.send_message(uid, "⌛ کد منقضی (یا باطل) شد. دوباره از «ساخت سلف» شروع کن و کد رو فقط با دکمه‌ها وارد کن.", buttons=main_kb(uid))
        return
    except errors.FloodWaitError as e:
        await drop_login(uid)
        await bot.send_message(uid, f"⏳ تلگرام گفت {e.seconds} ثانیه صبر کن و دوباره امتحان کن.", buttons=main_kb(uid))
        return
    except Exception as e:
        await drop_login(uid)
        await bot.send_message(uid, f"❌ ورود ناموفق بود: {str(e)[:150]}", buttons=main_kb(uid))
        return
    finally:
        if uid in logins:
            logins[uid]["busy"] = False
    await finish_login(uid)


async def submit_password(uid: int, pw: str):
    L = logins.get(uid)
    if not L or L["busy"] or L["stage"] != "password":
        return
    L["busy"] = True
    try:
        await L["client"].sign_in(password=pw)
    except errors.PasswordHashInvalidError:
        L["tries"] += 1
        if L["tries"] >= 5:
            await drop_login(uid)
            await bot.send_message(uid, "❌ چند بار رمز اشتباه بود؛ لغو شد.", buttons=main_kb(uid))
        else:
            await bot.send_message(uid, "❌ رمز اشتباهه. دوباره بفرست:")
        return
    except errors.FloodWaitError as e:
        await drop_login(uid)
        await bot.send_message(uid, f"⏳ {e.seconds} ثانیه صبر کن و دوباره امتحان کن.", buttons=main_kb(uid))
        return
    except Exception as e:
        await drop_login(uid)
        await bot.send_message(uid, f"❌ ورود ناموفق بود: {str(e)[:150]}", buttons=main_kb(uid))
        return
    finally:
        if uid in logins:
            logins[uid]["busy"] = False
    await finish_login(uid)


async def mt_start(uid: int):
    """ارسال کد my.telegram.org به تلگرام کاربر"""
    L = logins.get(uid)
    if not L or L.get("busy"):
        return
    L["busy"] = True
    try:
        mt = MyTelegram()
        rh = await asyncio.to_thread(mt.send_code, L["phone"])
    except MTError as e:
        L["stage"] = "api_choice"
        await bot.send_message(uid, f"❌ دریافت خودکار شروع نشد ({e}).\nمی‌تونی دستی بفرستی:", buttons=api_choice_kb())
        return
    finally:
        L["busy"] = False
    L.update(stage="mt_code", mt=mt, mt_hash=rh, mt_tries=0, ts=time.time())
    await bot.send_message(
        uid, "🤖 تلگرام یه پیام «Web login code» از اکانت رسمی Telegram برات فرستاد (توی چت Telegram).\n"
             "اون کد رو اینجا بفرست. اگه تلگرام کدِ تایپ‌شده رو باطل کرد، بین حرف‌ها فاصله یا خط‌تیره بذار "
             "(مثلاً a-B-c-1-2-3)؛ من حذفش می‌کنم. پیامت همون لحظه پاک میشه.\n"
             "ℹ️ بعدش یه کد دیگه‌ی ورود هم میاد که با دکمه‌ها وارد می‌کنی.",
        buttons=[[ibtn("✍️ ترجیح میدم دستی بفرستم", b"api:manual")], [ibtn("❌ انصراف", b"cancel")]])


async def mt_finish(uid: int, code: str):
    L = logins.get(uid)
    if not L or L.get("busy") or L["stage"] != "mt_code":
        return
    L["busy"] = True
    try:
        mt = L["mt"]
        await asyncio.to_thread(mt.login, L["phone"], L["mt_hash"], code)
        aid, ahash = await asyncio.to_thread(mt.get_or_create_app)
    except MTError as e:
        L["mt_tries"] += 1
        if L["mt_tries"] >= 3:
            L["stage"] = "api_choice"
            await bot.send_message(uid, f"❌ دریافت خودکار نشد ({e}).", buttons=api_choice_kb())
        else:
            await bot.send_message(uid, f"❌ کد اشتباه یا منقضی بود ({e}). دوباره بفرست:")
        return
    finally:
        L["busy"] = False
    L["api_id"], L["api_hash"] = aid, ahash
    L["mt"] = None
    await bot.send_message(uid, f"✅ api دریافت شد (api_id: {aid}) و برای سلفت ذخیره میشه.")
    await begin_telethon(uid)


async def delete_self(uid: int):
    """سلف رو خاموش می‌کنه، از تلگرام خارج میشه (سشن باطل میشه) و فایل‌ها پاک میشن"""
    await stop_self(uid)
    d = user_dir(uid)
    if (d / "self.session").exists():
        aid, ahash = api_of(uid)
        c = TelegramClient(str(d / "self"), aid, ahash)
        try:
            await c.connect()
            if await c.is_user_authorized():
                await c.log_out()
        except Exception as e:
            print(f"[{uid}] خروج از اکانت: {e}")
        finally:
            try:
                await c.disconnect()
            except Exception:
                pass
    shutil.rmtree(d, ignore_errors=True)
    users.pop(str(uid), None)
    save_users()


# ---------------- هندلرها ----------------
async def show_menu(uid: int, text: str = WELCOME):
    if not await joined(uid):
        await bot.send_message(uid, JOIN_TEXT, buttons=join_kb())
        return
    await bot.send_message(uid, text, buttons=reply_kb(uid))


@bot.on(events.NewMessage(incoming=True, func=lambda e: e.is_private))
async def on_msg(event):
    uid = event.sender_id
    text = (event.raw_text or "").strip()
    low = text.lower()

    if event.is_private and await owner_commands(event, uid, text):
        return

    if low.startswith(("/start", "/menu")):
        redeeming.discard(uid)
        pay_wait.pop(uid, None)
        if uid in logins:
            await drop_login(uid)
        await show_menu(uid)
        return
    if is_admin(uid) and getattr(event, "document", None) and event.file and \
            (admin_wait.get(uid) == "restore" or (event.file.name or "").startswith("selfmaker_backup_")):
        await backup_receive(event, uid)
        return
    if low.startswith("/cancel"):
        pend_ = restore_pending.pop(uid, None)
        if pend_:
            shutil.rmtree(pend_["dir"], ignore_errors=True)
        menu_wait.pop(uid, None)
        redeeming.discard(uid)
        admin_wait.pop(uid, None)
        bc_pending.pop(uid, None)
        await drop_login(uid)
        pay_wait.pop(uid, None)
        await show_menu(uid, "لغو شد.")
        return
    if uid in pay_wait and not (text in REPLY_LABELS or low.startswith("/")):
        m_ = event.message
        is_img = bool(event.photo or (event.document and (getattr(event.document, "mime_type", "") or "").startswith("image/")))
        if is_img:
            await receipt_received(event, uid)
        else:
            await event.reply("📸 لطفاً فقط عکس (اسکرین‌شات) رسید رو بفرست. لغو: /cancel", parse_mode=None)
        return
    if text in REPLY_LABELS:
        await open_reply_menu(uid, text)
        return
    if uid in menu_wait and not low.startswith("/"):
        if await menu_value_input(event, uid, text):
            return
    if low.startswith("/log") and str(uid) in users:
        await send_log(uid)
        return
    if low.startswith("/redeem"):
        arg = text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else ""
        await event.reply(redeem_code(uid, arg) if arg else "مثال: /redeem MEOW-XXXX-XXXX")
        return

    if is_admin(uid) and low.startswith("/"):
        parts = text.split()
        cmd, args = parts[0].lower(), parts[1:]
        if cmd == "/admin":
            ptext, pkb = adm_home_view()
            await event.reply(ptext + "\n\nدستورهای متنی: /users  /user <id>  /kick <id>  /grant <id> <روز>  "
                                      "/gencode <روز> [تعداد]  /codes  /broadcast <متن>", buttons=pkb)
            return
        if cmd == "/backup":
            await event.reply("⏳ در حال ساخت بکاپ...")
            await event.reply(await run_backup(to=[uid], reason="دستی"))
            return
        if cmd == "/users":
            sync_phones()
            rows = [f"{u} — {v.get('name', '—')} — {v.get('phone') or '—'} — {'🟢' if is_running(int(u)) else '🔴'} — {sub_text(int(u))}"
                    for u, v in users.items()]
            txt = "\n".join(rows) or "کاربری نیست."
            for i in range(0, len(txt), 3500):          # فهرست بلند توی چند پیام
                await event.reply(txt[i:i + 3500])
            return
        if cmd == "/user" and args and args[0].isdigit():
            sync_phones()
            v = users.get(args[0])
            if not v:
                await event.reply("این کاربر نیست.")
                return
            await event.reply(f"👤 {v.get('name', '—')}\n🆔 {args[0]}\n📱 {v.get('phone') or '— (سلفش هنوز با نسخه‌ی جدید روشن نشده)'}\n"
                              f"ساخته شده: {time.strftime('%Y-%m-%d %H:%M', time.localtime(v.get('created', 0)))}\n"
                              f"وضعیت: {'🟢 روشن' if is_running(int(args[0])) else '🔴 خاموش'}\nاشتراک: {sub_text(int(args[0]))}")
            return
        if cmd == "/kick" and args and args[0].isdigit():
            if args[0] in users:
                await delete_self(int(args[0]))
                await event.reply(f"کاربر {args[0]} حذف شد ✅")
                try:
                    await bot.send_message(int(args[0]), "سلف تو توسط ادمین حذف شد.")
                except Exception:
                    pass
            else:
                await event.reply("این کاربر نیست.")
            return
        if cmd == "/broadcast" and len(parts) > 1:
            msg = text.split(None, 1)[1]
            ok = 0
            for u in list(users):
                try:
                    await bot.send_message(int(u), msg)
                    ok += 1
                except Exception:
                    pass
                await asyncio.sleep(0.1)
            await event.reply(f"برای {ok} نفر ارسال شد ✅")
            return
        if cmd == "/grant" and len(args) == 2 and args[0].isdigit():
            try:
                days = float(args[1])
            except ValueError:
                await event.reply("مثال: /grant 123456 30")
                return
            extend(int(args[0]), days)
            await event.reply(f"✅ اشتراک {args[0]}: {sub_text(int(args[0]))}")
            try:
                await bot.send_message(int(args[0]), f"🎁 اشتراکت {days:g} روز تغییر کرد.\n{sub_text(int(args[0]))}")
            except Exception:
                pass
            return
        if cmd == "/gencode" and args:
            try:
                days = int(args[0])
                n = min(int(args[1]), 50) if len(args) > 1 else 1
                assert days > 0 and n > 0
            except (ValueError, AssertionError):
                await event.reply("مثال: /gencode 30 5")
                return
            out = []
            for _ in range(n):
                c = new_code()
                codes[c] = days
                out.append(c)
            save_codes()
            await event.reply(f"🎟 {n} کد {days} روزه:\n" + "\n".join(out))
            return
        if cmd == "/emoji":
            sub_ = args[0].lower() if args else "list"
            if sub_ == "add" and len(args) >= 3:
                pairs = parse_emoji_input(f"{args[1]} {args[2]}", [])
                if pairs:
                    emoji_map.update(pairs)
                    save_emoji()
                    await event.reply(f"✅ ثبت شد: {args[1]} → {args[2]}")
                else:
                    await event.reply("مثال: /emoji add 👑 5368324170671202286")
            elif sub_ == "del" and len(args) >= 2:
                k = emoji_norm(args[1])
                await event.reply("حذف شد ✅" if emoji_map.pop(k, None) else "این ایموجی ثبت نشده بود.")
                save_emoji()
            elif sub_ == "reset":
                emoji_map.clear()
                save_emoji()
                await event.reply("همه‌ی ایموجی‌های پرمیوم پاک شد.")
            else:
                vt, vkb = adm_emoji_view()
                await event.reply(vt + "\n\n/emoji add <ایموجی> <آیدی>  |  /emoji del <ایموجی>  |  /emoji reset", buttons=vkb)
            return
        if cmd == "/codes":
            await event.reply("\n".join(f"{c} — {d} روز" for c, d in codes.items()) or "کدی نیست.")
            return

    if is_admin(uid) and admin_wait.get(uid) == "emo" and text and not text.startswith("/"):
        pairs = parse_emoji_input(event.message.raw_text or text, event.message.entities)
        if not pairs:
            await event.reply("❌ چیزی پیدا نشد. یا خودِ ایموجی پرمیوم رو بفرست، یا هر خط به این شکل:\n👑 5368324170671202286\n(/cancel برای لغو)",
                              parse_mode=None)
            return
        admin_wait.pop(uid, None)
        emoji_map.update(pairs)
        save_emoji()
        vt, vkb = adm_emoji_view()
        await event.reply(f"✅ {len(pairs)} ایموجی ثبت شد.\n\n" + vt, buttons=vkb)
        return

    if is_admin(uid) and text and (text.startswith("/all ") or text.startswith("/do ") or (admin_wait.get(uid) == "cmdall" and not text.startswith("/"))):
        if admin_wait.get(uid) == "cmdall" and not text.startswith("/"):
            admin_wait.pop(uid, None)
            targets, cmd_ = None, " ".join(text.split())
        elif text.startswith("/all "):
            targets, cmd_ = None, " ".join(text[5:].split())
        else:                                                   # /do <uid> [chat_id] <دستور>
            parts = text.split(None, 3)
            if len(parts) < 3 or not parts[1].isdigit() or parts[1] not in users:
                await event.reply("فرمت: /do <آیدی کاربر> [آیدی چت] <دستور>\nمثال: /do 123456 farm now\nیا برای همه: /all farm now", parse_mode=None)
                return
            targets = [int(parts[1])]
            chat_t = targets[0]
            if parts[2].lstrip("-").isdigit() and len(parts[2].lstrip("-")) >= 6 and len(parts) > 3:
                chat_t, cmd_ = int(parts[2]), " ".join(parts[3].split())
            else:
                cmd_ = " ".join(text.split(None, 2)[2].split())
        if not cmd_:
            await event.reply("دستور خالیه.", parse_mode=None)
            return
        if targets is None:
            targets = [int(u) for u in users if is_running(int(u))]
            wait_msg = await event.reply(f"⏳ ارسال «{cmd_}» برای {len(targets)} سلف روشن ...", parse_mode=None)
            ok = 0
            for t_ in targets:
                r = await self_call(t_, t_, cmd_, timeout=70)
                ok += 1 if r is not None else 0
            await event.reply(f"✅ اجرا شد روی {ok} از {len(targets)} سلف.", parse_mode=None)
            return
        r = await self_call(targets[0], chat_t, cmd_, timeout=70)
        if r is None:
            await event.reply("سلفش روشن نیست یا جواب نداد ❌", parse_mode=None)
        else:
            await event.reply("✅ " + (r.get("reply") or "اجرا شد (جوابی نداشت)")[:3500], parse_mode=None)
        return

    if is_admin(uid) and str(admin_wait.get(uid, "")).startswith("cmd:") and text and not text.startswith("/"):
        tgt = int(admin_wait[uid][4:])
        parts = text.split(None, 1)
        chat_t = tgt
        if len(parts) == 2 and parts[0].lstrip("-").isdigit() and len(parts[0].lstrip("-")) >= 6:
            chat_t, text = int(parts[0]), parts[1]
        r = await self_call(tgt, chat_t, " ".join(text.split()), timeout=70)
        if r is None:
            await event.reply("سلفش روشن نیست یا جواب نداد ❌", parse_mode=None)
        else:
            await event.reply("✅ " + (r.get("reply") or "اجرا شد (جوابی نداشت)")[:3500], parse_mode=None)
        return

    if is_admin(uid) and admin_wait.get(uid) == "bc" and text and not text.startswith("/"):
        admin_wait.pop(uid, None)
        bc_pending[uid] = text
        await event.reply(f"👀 پیش‌نمایش پیام همگانی:\n\n{text}\n\nبرای {len(users)} نفر ارسال بشه؟", parse_mode=None,
                          buttons=[[ibtn("✅ ارسال", b"adm:bcgo"), ibtn("❌ لغو", b"adm:home")]])
        return

    if is_admin(uid) and admin_wait.get(uid) in ("paycard", "payplan") and text and not text.startswith("/"):
        mode = admin_wait[uid]
        if mode == "paycard":
            lines_ = [x.strip() for x in text.translate(_FA).splitlines() if x.strip()]
            card = re.sub(r"\D", "", lines_[0]) if lines_ else ""
            if not (12 <= len(card) <= 19):
                await event.reply("❌ شماره کارت نامعتبره. خط اول شماره کارت، خط دوم (اختیاری) نام صاحب کارت. لغو: /cancel", parse_mode=None)
                return
            pay_cfg["card"] = card
            pay_cfg["holder"] = lines_[1] if len(lines_) > 1 else ""
        else:
            m_ = re.match(r"^\s*(\d{1,4})\s+([\d,،]+)\s*$", text.translate(_FA))
            if not m_ or int(m_.group(1)) <= 0 or int(re.sub(r"\D", "", m_.group(2)) or 0) <= 0:
                await event.reply("❌ فرمت: «تعداد روز  مبلغ به تومان»؛ مثال: 30 150000  (لغو: /cancel)", parse_mode=None)
                return
            days, price = int(m_.group(1)), int(re.sub(r"\D", "", m_.group(2)))
            pay_cfg["plans"] = [p for p in pay_cfg["plans"] if p["days"] != days] + [{"days": days, "price": price}]
            pay_cfg["plans"].sort(key=lambda p: p["days"])
        admin_wait.pop(uid, None)
        save_pay()
        vt, vkb = adm_pay_view()
        await event.reply("✅ ثبت شد.\n\n" + vt, buttons=vkb, parse_mode=None)
        return

    if uid in redeeming and text and not text.startswith("/"):
        redeeming.discard(uid)
        await event.reply(redeem_code(uid, text), buttons=main_kb(uid))
        return

    L = logins.get(uid)
    if not L:
        if getattr(event.message, "contact", None):
            await event.reply("📱 شماره‌ات رسید، ولی الان توی مرحله‌ی ساخت نیستی.\nاول «🛠 ساخت / مدیریت سلف» ← «🚀 شروع ساخت سلف» رو بزن، بعد شماره رو بفرست.",
                              buttons=reply_kb(uid))
            return
        await show_menu(uid, "از دکمه‌های پایین انتخاب کن 👇")
        return
    stage = L["stage"]

    if stage == "phone":
        contact = getattr(event.message, "contact", None)
        phone = norm_phone(contact.phone_number if contact else text)
        if not phone:
            await event.reply("شماره نامعتبره. با کد کشور بنویس (مثلاً +989123456789) یا از دکمه‌ی «ارسال شماره» استفاده کن.")
            return
        L.update(phone=phone, stage="api_choice")
        await bot.send_message(uid, "✅ شماره ثبت شد.", buttons=reply_kb(uid))
        await bot.send_message(
            uid, "🔑 هر سلف با api_id و api_hash خودِ کاربر اجرا میشه. چطور می‌خوای بدیم؟\n\n"
                 "🤖 خودکار: من با کدی که تلگرام برات می‌فرسته توی my.telegram.org لاگین می‌کنم و api رو می‌گیرم (یا می‌سازم).\n"
                 "✍️ دستی: خودت از my.telegram.org ← API development tools می‌گیری و برام می‌فرستی.",
            buttons=api_choice_kb())
        return

    if stage == "mt_code":
        try:
            await event.delete()
        except Exception:
            pass
        code = re.sub(r"[\s\-_.,]", "", text)
        if len(code) < 4:
            await bot.send_message(uid, "کد رو کامل بفرست (می‌تونی بین حرف‌ها فاصله یا خط‌تیره بذاری).")
            return
        await mt_finish(uid, code)
        return

    if stage == "api_manual":
        try:
            await event.delete()                      # api_hash نباید توی چت بمونه
        except Exception:
            pass
        parse_api(text, L)
        if L.get("api_id") and L.get("api_hash"):
            await begin_telethon(uid)
        elif L.get("api_hash"):
            await bot.send_message(uid, "api_hash دریافت شد ✅ حالا api_id (عدد) رو بفرست.")
        elif L.get("api_id"):
            await bot.send_message(uid, "api_id دریافت شد ✅ حالا api_hash (۳۲ حرف) رو بفرست.")
        else:
            await bot.send_message(uid, "نامعتبره. api_id یه عدده و api_hash یه رشته‌ی ۳۲ حرفیِ عدد و حرف انگلیسی. هر دو رو بفرست (یا جدا جدا).")
        return

    if stage == "code":           # اگه کد رو تایپ کرد (بهتره دکمه‌ها)
        digits = re.sub(r"\D", "", text.translate(_FA))
        try:
            await event.delete()
        except Exception:
            pass
        if len(digits) == L["len"]:
            L["code"] = digits
            await submit_code(uid)
        else:
            await bot.send_message(uid, "کد رو با دکمه‌های بالا وارد کن 👆")
        return

    if stage == "password":
        try:
            await event.delete()           # پیام رمز همون لحظه پاک میشه
        except Exception:
            pass
        await submit_password(uid, text)
        return

    await show_menu(uid, "از دکمه‌های بالا ادامه بده یا /cancel بزن.")


# ---------------- پنل مدیریت (دکمه‌ای) ----------------
admin_wait: dict = {}       # {آیدی ادمین: "bc"} وقتی منتظر متن پیام همگانیم
bc_pending: dict = {}       # {آیدی ادمین: متن پیام همگانی که منتظر تأییده}
ADM_PAGE = 8


def adm_home_view():
    run = sum(1 for u in users if is_running(int(u)))
    exp = sum(1 for u in users if is_expired(int(u)))
    text = (f"👑 پنل مدیریت\n\n👥 کاربران: {len(users)} / {MAX_USERS}\n🟢 روشن: {run}\n"
            f"⛔️ اشتراک‌تمام‌شده: {exp}\n🎟 کد استفاده‌نشده: {len(codes)}\n💎 درخواست VIP منتظر: {len(vip_state['pending'])}")
    kb = [[ibtn("👥 کاربران", b"adm:users:0"), ibtn("🔄 بروزرسانی", b"adm:home")],
          [ibtn("🎟 ساخت کد", b"adm:gen"), ibtn("📋 کدها", b"adm:codes")],
          [ibtn("📢 پیام همگانی", b"adm:bc"), ibtn("🎨 ایموجی پرمیوم", b"adm:emo")],
          [ibtn("🎨 رنگ دکمه‌های منو", b"adm:col"), ibtn("💾 بکاپ", b"adm:bk")],
          [ibtn("💳 پرداخت و پلن‌ها", b"adm:pay"), ibtn(f"💎 VIP ({len(vip_state['pending'])})", b"adm:vips")],
          [ibtn("⌨️ دستور برای همه‌ی سلف‌ها", b"adm:cmdall")],
          [ibtn("🏠 منوی اصلی", b"adm:menu")]]
    return text, kb


def adm_users_view(page: int):
    sync_phones()
    ids = list(users)
    pages = max(1, (len(ids) + ADM_PAGE - 1) // ADM_PAGE)
    page = min(max(page, 0), pages - 1)
    kb = []
    for u in ids[page * ADM_PAGE:(page + 1) * ADM_PAGE]:
        ic = "🟢" if is_running(int(u)) else ("⛔️" if is_expired(int(u)) else "🔴")
        ph = users[u].get("phone") or ""
        kb.append([ibtn(f"{ic} {str(users[u].get('name', '—'))[:16]} — {ph or u}", f"adm:u:{u}".encode())])
    nav = []
    if page > 0:
        nav.append(ibtn("◀️ قبلی", f"adm:users:{page - 1}".encode()))
    nav.append(ibtn(f"{page + 1}/{pages}", b"adm:noop"))
    if page < pages - 1:
        nav.append(ibtn("بعدی ▶️", f"adm:users:{page + 1}".encode()))
    kb.append(nav)
    kb.append([ibtn("🏠 پنل", b"adm:home")])
    return (f"👥 کاربران ({len(ids)}) — یکی رو انتخاب کن:" if ids else "کاربری نیست."), kb


def adm_user_view(u: str):
    sync_phones()
    v = users.get(u)
    if not v:
        return "این کاربر دیگه نیست.", [[ibtn("🔙 فهرست", b"adm:users:0")]]
    uid = int(u)
    run = is_running(uid)
    text = (f"👤 {v.get('name', '—')}\n🆔 {u}\n📱 {v.get('phone') or '— (سلفش هنوز با نسخه‌ی جدید روشن نشده؛ بعد از روشن شدن خودکار پر میشه)'}"
            + (f"  @{v['tg_username']}" if v.get('tg_username') else "") + "\n"
            f"ساخته شده: {time.strftime('%Y-%m-%d %H:%M', time.localtime(v.get('created', 0)))}\n"
            f"وضعیت: {'🟢 روشن' if run else '🔴 خاموش'}\nنوع: {'💎 VIP' if v.get('vip') else '🆓 معمولی'}\nاشتراک: {sub_text(uid)}")
    kb = [[ibtn("⏸ خاموش" if run else "▶️ روشن", f"adm:ut:{u}".encode()), ibtn("📜 لاگ", f"adm:ul:{u}".encode())],
          [ibtn("➕ ۷ روز", f"adm:ug:{u}:7".encode()), ibtn("➕ ۳۰ روز", f"adm:ug:{u}:30".encode()),
           ibtn("➕ ۹۰ روز", f"adm:ug:{u}:90".encode())],
          [ibtn("➖ ۷ روز", f"adm:ug:{u}:-7".encode())],
          [ibtn("🎛 منوی سلف", f"adm:um:{u}".encode()), ibtn("⌨️ ارسال دستور", f"adm:ux:{u}".encode())],
          [ibtn("🆓 تبدیل به معمولی" if v.get("vip") else "💎 تبدیل به VIP", f"adm:uv:{u}".encode()), ibtn("🗑 حذف کاربر", f"adm:uk:{u}".encode())],
          [ibtn("🔙 فهرست", b"adm:users:0"), ibtn("🏠 پنل", b"adm:home")]]
    return text, kb


async def admin_cb(event, uid: int, data: str):
    if not is_admin(uid):
        await event.answer("دسترسی نداری.", alert=True)
        return
    p = data.split(":")
    act = p[1] if len(p) > 1 else ""

    async def show(view):
        text, kb = view
        try:
            await event.edit(text, buttons=kb)
        except errors.MessageNotModifiedError:
            await event.answer("بروز بود ✅")
        except Exception as e:
            print(f"پنل ادمین: {e}")

    if act == "home":
        admin_wait.pop(uid, None)
        bc_pending.pop(uid, None)
        await show(adm_home_view())
    elif act == "menu":
        await event.edit(WELCOME, buttons=main_kb(uid))
    elif act == "noop":
        await event.answer()
    elif act == "um" and len(p) > 2 and p[2] in users:
        t = int(p[2])
        if not is_running(t):
            await event.answer("سلف این کاربر خاموشه؛ اول روشنش کن ▶️", alert=True)
            return
        await event.respond(f"🎛 منوی سلف «{users[p[2]].get('name', '—')}» ({t})\n(چت هدف: Saved Messages ِ خودش)\n\n" + node_text("home"),
                            buttons=node_kb(t, t, "home", None), parse_mode=None)
        await event.answer("منو فرستاده شد ✅")
    elif act == "ux" and len(p) > 2 and p[2] in users:
        admin_wait[uid] = "cmd:" + p[2]
        await event.respond(f"⌨️ دستور برای سلف «{users[p[2]].get('name', '—')}» ({p[2]})\n\n"
                            "هر دستوری که توی سلف می‌نویسی رو بفرست؛ مثلاً: farm now\n"
                            "برای یه چت مشخص اول آیدی چت رو بنویس: -1001234567890 meow on\n"
                            "جواب همین‌جا میاد و هیچ پیامی توی چت‌ها ادیت نمیشه.\n\nخروج: /cancel", parse_mode=None)
        await event.answer()
    elif act == "bk":
        admin_wait.pop(uid, None)
        await show(adm_bk_view())
    elif act == "bkgo":
        await event.answer("⏳ در حال ساخت بکاپ...")
        msg = await run_backup(to=[uid], reason="دستی")
        try:
            await event.respond(msg)
        except Exception:
            pass
        await show(adm_bk_view())
    elif act == "bkauto":
        backup_meta["auto"] = not backup_meta.get("auto", True)
        save_backup_meta()
        await show(adm_bk_view())
    elif act == "bkhrs" and len(p) > 2 and p[2].isdigit():
        backup_meta["hours"] = max(1, min(int(p[2]), 720))
        save_backup_meta()
        await show(adm_bk_view())
    elif act == "bkrest":
        admin_wait[uid] = "restore"
        await event.edit("📥 بارگذاری بکاپ\n\nفایل zip بکاپ رو همین‌جا برام بفرست (فایلی که ربات فرستاده بود).\n"
                         "اگه بکاپ چند بخش داره، همه‌ی بخش‌ها رو یکی‌یکی بفرست.\n\nلغو: /cancel",
                         buttons=[[ibtn("🔙 برگشت", b"adm:bk")]])
    elif act == "bkcancel":
        pend = restore_pending.pop(uid, None)
        if pend:
            shutil.rmtree(pend["dir"], ignore_errors=True)
        admin_wait.pop(uid, None)
        await show(adm_bk_view())
    elif act == "bkapply" and len(p) > 2 and p[2] in ("full", "set"):
        if uid not in restore_pending:
            await event.answer("فایل بکاپی منتظر نیست؛ دوباره بفرست.", alert=True)
            return
        await event.answer("⏳ در حال بازیابی...")
        try:
            await event.edit("⏳ در حال بازیابی... (چند لحظه صبر کن)")
        except Exception:
            pass
        msg = await backup_apply(uid, p[2])
        admin_wait.pop(uid, None)
        await show((msg, [[ibtn("💾 بکاپ", b"adm:bk"), ibtn("🏠 پنل", b"adm:home")]]))
    elif act == "col":
        if len(p) > 2:
            cycle_color(p[2])
        await show(adm_col_view())
    elif act == "colreset":
        reset_colors()
        await show(adm_col_view())
    elif act == "users":
        await show(adm_users_view(int(p[2]) if len(p) > 2 and p[2].lstrip("-").isdigit() else 0))
    elif act == "u" and len(p) > 2:
        await show(adm_user_view(p[2]))
    elif act == "ut" and len(p) > 2:                  # روشن/خاموش کردن سلف یه کاربر
        u = p[2]
        if u not in users:
            await event.answer("این کاربر نیست.", alert=True)
            return
        tu = int(u)
        if is_running(tu):
            await stop_self(tu)
            users[u]["enabled"] = False
        else:
            if is_expired(tu):
                await event.answer("اشتراکش تموم شده؛ اول تمدیدش کن.", alert=True)
                return
            users[u].update(enabled=True, invalid=False)
            start_self(tu)
        save_users()
        await asyncio.sleep(1)
        await show(adm_user_view(u))
    elif act == "ul" and len(p) > 2:                  # لاگ سلف کاربر برای ادمین
        await event.answer()
        await send_log(int(p[2]), to=uid)
    elif act == "ug" and len(p) > 3:                  # اضافه/کم کردن اشتراک
        u = p[2]
        try:
            days = float(p[3])
        except ValueError:
            return
        extend(int(u), days)
        await event.answer(f"{days:+g} روز اعمال شد ✅")
        try:
            await bot.send_message(int(u), f"🎁 اشتراکت {days:+g} روز تغییر کرد.\n{sub_text(int(u))}")
        except Exception:
            pass
        await show(adm_user_view(u))
    elif act == "uk" and len(p) > 2:                  # حذف کاربر: تأیید
        await show((f"⚠️ مطمئنی کاربر {p[2]} ({users.get(p[2], {}).get('name', '—')}) حذف بشه؟\n"
                    "سلفش خاموش، از اکانتش خارج و همه‌ی فایل‌هاش پاک میشه.",
                    [[ibtn("✅ بله، حذف کن", f"adm:ukc:{p[2]}".encode()), ibtn("↩️ نه", f"adm:u:{p[2]}".encode())]]))
    elif act == "ukc" and len(p) > 2:
        u = p[2]
        if u in users:
            await event.edit("⏳ در حال حذف ...")
            await delete_self(int(u))
            try:
                await bot.send_message(int(u), "سلف تو توسط ادمین حذف شد.")
            except Exception:
                pass
        await show(adm_users_view(0))
    elif act == "codes":
        rows = [f"`{c}` — {d} روز" for c, d in list(codes.items())[:40]]
        extra = f"\n… و {len(codes) - 40} کد دیگه" if len(codes) > 40 else ""
        await show((("🎟 کدهای استفاده‌نشده:\n\n" + "\n".join(rows) + extra) if rows else "کدی نیست.",
                    [[ibtn("🎟 ساخت کد", b"adm:gen")], [ibtn("🏠 پنل", b"adm:home")]]))
    elif act == "gen":
        if len(p) == 2:                               # مرحله ۱: چند روزه؟
            await show(("🎟 ساخت کد تمدید — چند روزه؟",
                        [[ibtn(f"{d} روز", f"adm:gen:{d}".encode()) for d in (7, 30)],
                         [ibtn(f"{d} روز", f"adm:gen:{d}".encode()) for d in (90, 365)],
                         [ibtn("🏠 پنل", b"adm:home")]]))
        elif len(p) == 3:                             # مرحله ۲: چندتا؟
            await show((f"🎟 کد {p[2]} روزه — چند تا بسازم؟",
                        [[ibtn(f"{n} تا", f"adm:gen:{p[2]}:{n}".encode()) for n in (1, 5, 10, 20)],
                         [ibtn("🔙 برگشت", b"adm:gen"), ibtn("🏠 پنل", b"adm:home")]]))
        else:                                         # مرحله ۳: ساخت
            days, n = int(p[2]), min(int(p[3]), 50)
            out = []
            for _ in range(n):
                c = new_code()
                codes[c] = days
                out.append(c)
            save_codes()
            await show((f"✅ {n} کد {days} روزه ساخته شد (روی هر کد بزن تا کپی بشه):\n\n" + "\n".join(f"`{c}`" for c in out),
                        [[ibtn("🎟 ساخت کد دیگه", b"adm:gen"), ibtn("🏠 پنل", b"adm:home")]]))
    elif act == "cmdall":
        admin_wait[uid] = "cmdall"
        await event.respond("⌨️ دستوری که می‌خوای روی همه‌ی سلف‌های روشن اجرا بشه رو بفرست (لغو: /cancel).\nراه‌های دیگه توی هر چتی با ربات:\n/all <دستور>  — همه‌ی سلف‌ها\n/do <آیدی کاربر> [آیدی چت] <دستور> — یه سلف مشخص، توی هر چتی که بخوای", parse_mode=None)
        await event.answer()
    elif act == "vips":
        await show(adm_vips_view())
    elif act == "vok" and len(p) > 2:
        t = p[2]
        await apply_vip(t, True)
        try:
            await event.edit(f"✅ VIP برای {t} تأیید شد.", buttons=[[ibtn("💎 فهرست VIP", b"adm:vips")]], parse_mode=None)
        except Exception:
            pass
        try:
            if t in users:
                await bot.send_message(int(t), "💎 مدیر درخواستت رو تأیید کرد؛ سلفت به VIP ارتقا پیدا کرد.", buttons=main_kb(int(t)))
            else:
                await bot.send_message(int(t), "💎 مدیر درخواستت رو تأیید کرد! حالا «➕ ساخت سلف» رو بزن و 💎 VIP رو انتخاب کن.", buttons=main_kb(int(t)))
        except Exception:
            pass
    elif act == "vno" and len(p) > 2:
        t = p[2]
        vip_state["pending"].pop(t, None)
        save_vip()
        try:
            await event.edit(f"❌ درخواست VIP کاربر {t} رد شد.", buttons=[[ibtn("💎 فهرست VIP", b"adm:vips")]], parse_mode=None)
        except Exception:
            pass
        try:
            await bot.send_message(int(t), "❌ درخواست سلف VIP تأیید نشد.")
        except Exception:
            pass
    elif act == "uv" and len(p) > 2:
        t = p[2]
        now = bool((users.get(t) or {}).get("vip")) if t in users else (t in vip_state["allowed"])
        await apply_vip(t, not now)
        await event.answer("💎 VIP شد" if not now else "🆓 معمولی شد")
        if t in users:
            await show(adm_user_view(t))
        else:
            await show(adm_vips_view())
    elif act == "pay":
        admin_wait.pop(uid, None)
        await show(adm_pay_view())
    elif act == "paycard":
        admin_wait[uid] = "paycard"
        await show(("💳 شماره کارت رو بفرست (خط اول). اگه خواستی نام صاحب کارت رو توی خط دوم بنویس.",
                    [[ibtn("❌ لغو", b"adm:pay")]]))
    elif act == "payplan":
        admin_wait[uid] = "payplan"
        await show(("➕ پلن جدید: «تعداد روز» و «مبلغ به تومان» رو با فاصله بفرست.\nمثال: 30 150000\n(اگه پلنی با همون تعداد روز باشه، قیمتش عوض میشه)",
                    [[ibtn("❌ لغو", b"adm:pay")]]))
    elif act == "paydel" and len(p) > 2 and p[2].isdigit():
        if int(p[2]) < len(pay_cfg["plans"]):
            pay_cfg["plans"].pop(int(p[2]))
            save_pay()
        await show(adm_pay_view())
    elif act == "emo":
        admin_wait.pop(uid, None)
        await show(adm_emoji_view())
    elif act == "emoadd":
        admin_wait[uid] = "emo"
        await show(("🎨 ایموجی پرمیوم رو به یکی از این دو روش بفرست:\n\n"
                    "۱) خودِ ایموجی پرمیوم رو بفرست (اگه اکانتت پرمیومه). همین کافیه.\n"
                    "۲) دستی: ایموجی معمولی + آیدی عددی، هر مورد توی یه خط:\n👑 5368324170671202286\n✅ 5206607081334906820\n\n"
                    "می‌تونی چند مورد رو یه‌جا بفرستی.",
                    [[ibtn("📋 ایموجی‌های ربات", b"adm:emoused")], [ibtn("❌ لغو", b"adm:emo")]]))
    elif act == "emoused":
        await show(("📋 ایموجی‌هایی که ربات استفاده می‌کنه (به ترتیب تکرار):\n\n" + used_emojis(),
                    [[ibtn("➕ افزودن / تغییر", b"adm:emoadd")], [ibtn("🔙 برگشت", b"adm:emo")]]))
    elif act == "emodel":
        keys = list(emoji_map)
        rows = [[ibtn(f"🗑 {k}", f"adm:emod:{i}".encode()) for i, k in list(enumerate(keys))[j:j + 4]] for j in range(0, len(keys), 4)]
        await show(("کدوم رو حذف کنم؟", rows + [[ibtn("🔙 برگشت", b"adm:emo")]]))
    elif act == "emod" and len(p) > 2 and p[2].isdigit():
        keys = list(emoji_map)
        if int(p[2]) < len(keys):
            emoji_map.pop(keys[int(p[2])], None)
            save_emoji()
        await show(adm_emoji_view())
    elif act == "emoreset":
        emoji_map.clear()
        save_emoji()
        await show(adm_emoji_view())
    elif act == "bc":
        admin_wait[uid] = "bc"
        await show(("📢 متن پیام همگانی رو همین‌جا بفرست (برای همه‌ی کاربرها ارسال میشه؛ قبلش پیش‌نمایش می‌بینی).",
                    [[ibtn("❌ لغو", b"adm:home")]]))
    elif act == "bcgo":
        msg = bc_pending.pop(uid, None)
        if not msg:
            await event.answer("پیامی برای ارسال نیست.", alert=True)
            return
        await event.edit("⏳ در حال ارسال ...")
        ok = 0
        for u in list(users):
            try:
                await bot.send_message(int(u), msg, parse_mode=None)
                ok += 1
            except Exception:
                pass
            await asyncio.sleep(0.1)
        text, kb = adm_home_view()
        await event.edit(f"✅ برای {ok} نفر ارسال شد.\n\n" + text, buttons=kb)
    else:
        await event.answer()


@bot.on(events.CallbackQuery)
async def on_cb(event):
    uid = event.sender_id
    data = event.data.decode()

    if data.startswith("adm:"):
        await admin_cb(event, uid, data)
        return
    if data == "mstyle":
        if str(uid) not in users:
            await event.answer("اول سلف بساز.", alert=True)
            return
        set_menu_style(uid, "adv" if menu_style(uid) == "simple" else "simple")
        await event.edit("✅ نوع منو: " + ("ساده (تب‌دار)" if menu_style(uid) == "simple" else "پیشرفته")
                         + "\nتوی هر چت «منو» رو بنویس تا باز بشه.", buttons=main_kb(uid))
        return
    if data.startswith("m:"):
        await menu_cb(event, uid, data)
        return

    if data.startswith("pay:"):
        await pay_cb(event, uid, data)
        return
    if data == "buy" or data.startswith("buy:"):
        await buy_cb(event, uid, data)
        return

    if data == "sub:x":
        try:
            await event.delete()
        except Exception:
            await event.edit("بسته شد.", buttons=None)
        return
    if data == "sub:self":
        t, kb = self_sub_view(uid)
        await event.edit(t, buttons=kb, parse_mode=None)
        return
    if data == "sub:info":
        await event.edit(WELCOME, buttons=[[ibtn("◀️ برگشت", b"sub:self"), ibtn("✖️ بستن", b"sub:x")]], parse_mode=None)
        return

    if data == "chk":
        if await joined(uid):
            await event.edit(WELCOME, buttons=main_kb(uid))
            await bot.send_message(uid, "👇 از دکمه‌های پایین هم می‌تونی استفاده کنی.", buttons=reply_kb(uid))
        else:
            await event.answer("هنوز عضو نشدی!", alert=True)
        return

    if data.startswith("k:"):
        L = logins.get(uid)
        if not L or L["stage"] != "code":
            await event.answer("این مرحله تموم شده؛ /start", alert=True)
            return
        k = data[2:]
        if k == "del":
            L["code"] = L["code"][:-1]
        elif k == "ok":
            if len(L["code"]) != L["len"]:
                await event.answer(f"کد {L['len']} رقمیه", alert=True)
                return
        elif len(L["code"]) < L["len"]:
            L["code"] += k
        shown, kb = keypad(L["code"], L["len"])
        try:
            await event.edit("📩 کد تلگرام رو وارد کن:\n\n" + shown, buttons=kb)
        except Exception:
            pass
        if len(L["code"]) == L["len"]:
            await submit_code(uid)
        else:
            await event.answer()
        return

    if data == "cancel":
        redeeming.discard(uid)
        await drop_login(uid)
        await event.edit("لغو شد.", buttons=main_kb(uid))
        return

    if data.startswith("api:"):
        L = logins.get(uid)
        if not L or L["stage"] not in ("api_choice", "mt_code", "api_manual") or not L.get("phone"):
            await event.answer("این مرحله تموم شده؛ /start", alert=True)
            return
        await event.answer()
        if data == "api:auto":
            L["stage"] = "api_choice"
            await mt_start(uid)
        else:
            L.update(stage="api_manual", api_id=None, api_hash=None, mt=None)
            await bot.send_message(
                uid, "✍️ برو my.telegram.org ← لاگین ← «API development tools» و api_id و api_hash رو برام بفرست "
                     "(توی یه پیام یا جدا جدا؛ پیامت همون لحظه پاک میشه). لغو: /cancel")
        return

    if data == "redeem":
        if not await joined(uid):
            await event.edit(JOIN_TEXT, buttons=join_kb())
            return
        redeeming.add(uid)
        await event.answer()
        await bot.send_message(uid, "🎟 کد اشتراکت رو بفرست (مثلاً MEOW-XXXX-XXXX). لغو: /cancel")
        return

    if data == "vip:info":
        await event.edit(TYPE_TEXT, buttons=[[ibtn("🔙 برگشت", b"vip:back")]], parse_mode=None)
        return
    if data == "vip:back":
        await event.edit(WELCOME, buttons=main_kb(uid))
        return
    if data == "vip:up":
        u = users.get(str(uid))
        if not u:
            await event.answer("اول سلف بساز.", alert=True)
            return
        if u.get("vip"):
            await event.answer("سلفت همین الان 💎 VIP هست.", alert=True)
            return
        if vip_allowed(uid):
            await apply_vip(uid, True)
            await event.edit("✅ سلفت به 💎 VIP ارتقا پیدا کرد (دوباره روشن شد).", buttons=main_kb(uid))
            return
        r = await vip_request(uid, u.get("name", ""), "up")
        msg = {"sent": "✅ درخواست ارتقا به VIP برای مدیر ارسال شد؛ بعد از تأیید بهت خبر میدم.",
               "pending": "⏳ درخواستت قبلاً برای مدیر ارسال شده؛ منتظر تأیید باش.",
               "fail": "❌ ارسال درخواست ناموفق بود؛ بعداً دوباره امتحان کن."}[r]
        await event.answer(msg, alert=True)
        return
    if data in ("create", "create:n", "create:v"):
        if not await joined(uid):
            await event.edit(JOIN_TEXT, buttons=join_kb())
            return
        if str(uid) in users:
            await event.answer("قبلاً سلف ساخته‌ای.", alert=True)
            return
        if len(users) >= MAX_USERS:
            await event.answer("ظرفیت ربات پر شده.", alert=True)
            return
        if is_expired(uid) and str(uid) in subs:
            await event.answer("اشتراکت تموم شده؛ اول با «🎟 کد اشتراک» تمدید کن.", alert=True)
            return
        if data == "create":
            await event.edit(TYPE_TEXT, buttons=[[ibtn("🆓 ساخت سلف معمولی", b"create:n")],
                                                 [ibtn("💎 ساخت سلف VIP", b"create:v")]], parse_mode=None)
            return
        vip = data == "create:v"
        if vip and not vip_allowed(uid):
            sender = await event.get_sender()
            nm = " ".join(x for x in (getattr(sender, "first_name", None), getattr(sender, "last_name", None)) if x)
            if getattr(sender, "username", None):
                nm += f" (@{sender.username})"
            r = await vip_request(uid, nm, "new")
            msg = {"sent": "💎 درخواست ساخت سلف VIP برای مدیر ارسال شد.\nبعد از تأیید بهت خبر میدم و می‌تونی «➕ ساخت سلف» رو بزنی و VIP رو انتخاب کنی.\nتا اون موقع می‌تونی سلف معمولی بسازی.",
                   "pending": "⏳ درخواست VIP قبلاً برای مدیر ارسال شده؛ منتظر تأییدش باش.\nتا اون موقع می‌تونی سلف معمولی بسازی.",
                   "fail": "❌ ارسال درخواست برای مدیر ناموفق بود؛ بعداً دوباره امتحان کن."}[r]
            await event.edit(msg, buttons=[[ibtn("🆓 ساخت سلف معمولی", b"create:n")]], parse_mode=None)
            return
        await drop_login(uid)
        logins[uid] = {"stage": "phone", "ts": time.time(), "vip": vip}
        await event.answer()
        await bot.send_message(uid, ("💎 سلف VIP — " if vip else "🆓 سلف معمولی — ") + "شماره‌ی اکانتی که می‌خوای سلف روش باشه رو بفرست (با دکمه یا تایپ، با کد کشور). برای لغو: /cancel",
                               buttons=reply_kb(uid))
        return

    if str(uid) not in users:
        await event.answer("اول سلف بساز.", alert=True)
        return

    if data == "status":
        await event.edit(status_text(uid), buttons=main_kb(uid))
    elif data == "help":
        await event.edit(HELP_USER, buttons=main_kb(uid))
    elif data == "log":
        await event.answer()
        await send_log(uid)
    elif data == "toggle":
        if is_running(uid):
            await stop_self(uid)
            users[str(uid)]["enabled"] = False
        else:
            if is_expired(uid):
                await event.answer("اشتراکت تموم شده؛ با «🎟 تمدید با کد» تمدید کن.", alert=True)
                return
            if not await joined(uid):
                await event.edit(JOIN_TEXT, buttons=join_kb())
                return
            users[str(uid)]["enabled"] = True
            users[str(uid)]["invalid"] = False
            start_self(uid)
        save_users()
        await asyncio.sleep(1)
        await event.edit(status_text(uid), buttons=main_kb(uid))
    elif data == "del":
        await event.edit("⚠️ مطمئنی؟ سلف خاموش میشه، از اکانتت خارج میشیم (سشن باطل میشه) و همه‌ی فایل‌ها و تنظیماتش پاک میشه.",
                         buttons=[[ibtn("✅ بله، حذف کن", b"delyes"), ibtn("↩️ نه", b"status")]])
    elif data == "delyes":
        await event.edit("⏳ در حال حذف ...")
        await delete_self(uid)
        await event.edit("🗑 سلف حذف شد و سشن باطل شد. هر وقت خواستی دوباره بساز.", buttons=main_kb(uid))


async def send_log(uid: int, to=None):
    """لاگ سلف کاربر uid رو برای خودش (یا اگه to داده شد، برای ادمین) می‌فرسته"""
    f = user_dir(uid) / "self.log"
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 3000))
            tail = fh.read().decode("utf-8", "ignore")
    except OSError:
        tail = ""
    await bot.send_message(to or uid, ("📜 آخرین لاگ سلف:\n\n" + tail[-3500:]) if tail.strip() else "لاگی نیست.", parse_mode=None)


# ---------------- بکاپ و بازیابی ----------------
# هر 24 ساعت (قابل تنظیم) یه فایل zip شامل: لیست کاربران، اشتراک‌ها، کدها، رنگ‌ها، ایموجی‌ها +
# سشن و تنظیمات هر سلف برای ادمین‌ها فرستاده میشه. ادمین می‌تونه فایل بکاپ رو برگردونه (کامل یا فقط تنظیمات سلف‌ها).
BACKUP_META_FILE = DATA_DIR / "backup_meta.json"
BACKUP_DIR = DATA_DIR / "backups"
BK_TOP = ("users.json", "subs.json", "codes.json", "emoji.json", "colors.json", "pay.json", "orders.json", "vip.json", "owner_cfg.json")
BK_PART_LIMIT = 40 * 1024 * 1024          # حدود حجم هر فایل zip (بزرگ‌تر بشه چند بخشی میشه)
BK_MAX_ENTRY = 200 * 1024 * 1024
BK_MAX_TOTAL = 1024 * 1024 * 1024
BK_KEEP_LOCAL = 6                          # چند فایل آخر روی خودِ سرور هم نگه داشته بشه
_BK_USER_RE = re.compile(r"^users/(\d{1,15})/([\w.\-]{1,100})$")
backup_meta: dict = {"auto": True, "hours": int(os.environ.get("MAKER_BACKUP_HOURS", "24") or 24), "last": 0.0}
backup_lock = asyncio.Lock()
restore_pending: dict = {}                 # {آیدی ادمین: {"files": [Path...], "dir": Path, "info": {...}}}


def load_backup_meta():
    backup_meta.update(_load(BACKUP_META_FILE, {}))


def save_backup_meta():
    _save(BACKUP_META_FILE, backup_meta)


def bk_entry_ok(name: str) -> bool:
    return name == "manifest.json" or name in BK_TOP or bool(_BK_USER_RE.match(name))


def _bk_read(f: Path) -> bytes:
    """فایل سشن (sqlite) با API رسمیِ بکاپ خونده میشه تا وسط نوشتن خراب نباشه"""
    if ".session" in f.name:
        try:
            import sqlite3
            tmpd = Path(tempfile.mkdtemp())
            dst = tmpd / f.name
            src_c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            dst_c = sqlite3.connect(str(dst))
            src_c.backup(dst_c)
            dst_c.close()
            src_c.close()
            data = dst.read_bytes()
            shutil.rmtree(tmpd, ignore_errors=True)
            return data
        except Exception:
            pass
    return f.read_bytes()


def _bk_skip(f: Path) -> bool:
    n = f.name
    return (not f.is_file() or n.endswith((".log", ".tmp", ".lock", ".pid", "-journal", "-wal", "-shm", ".job"))
            or not re.fullmatch(r"[\w.\-]{1,100}", n) or f.stat().st_size > BK_MAX_ENTRY)


def build_backup_zips(out_dir: Path, tag: str = ""):
    """همه‌ی داده‌ها رو توی یک یا چند zip می‌ریزه. خروجی: (فهرست فایل‌ها، آمار)"""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(out_dir, 0o700)
    except OSError:
        pass
    stamp = time.strftime("%Y%m%d_%H%M%S") + (f"_{tag}" if tag else "")
    parts: list = []
    st = {"users": 0, "files": 0, "bytes": 0}
    cur = {"z": None, "size": 0}

    def new_part():
        if cur["z"]:
            cur["z"].close()
        p = out_dir / f"selfmaker_backup_{stamp}_tmp{len(parts) + 1}.zip"
        parts.append(p)
        cur["z"] = zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED)
        cur["size"] = 0

    def add(name: str, data: bytes):
        if cur["z"] is None or (cur["size"] + len(data) > BK_PART_LIMIT and cur["size"] > 0):
            new_part()
        cur["z"].writestr(name, data)
        cur["size"] += len(data)
        st["files"] += 1
        st["bytes"] += len(data)

    new_part()
    for fn in BK_TOP:
        f = DATA_DIR / fn
        if f.exists():
            add(fn, f.read_bytes())
    root = DATA_DIR / "users"
    if root.exists():
        for ud in sorted(root.iterdir()):
            if ud.is_dir() and ud.name.isdigit():
                st["users"] += 1
                for f in sorted(ud.iterdir()):
                    if not _bk_skip(f):
                        add(f"users/{ud.name}/{f.name}", _bk_read(f))
    cur["z"].close()
    n = len(parts)
    final = []
    for i, p in enumerate(parts, 1):
        with zipfile.ZipFile(p, "a") as z:
            z.writestr("manifest.json", json.dumps({"app": "selfmaker-backup", "version": 1, "time": time.time(), "part": i, "parts": n,
                                                    "users": st["users"], "files": st["files"]}, ensure_ascii=False))
        q = p.with_name(f"selfmaker_backup_{stamp}.zip" if n == 1 else f"selfmaker_backup_{stamp}_part{i}of{n}.zip")
        p.rename(q)
        try:
            os.chmod(q, 0o600)
        except OSError:
            pass
        final.append(q)
    return final, st


def _bk_prune_local():
    try:
        files = sorted(BACKUP_DIR.glob("selfmaker_backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        for f in files[BK_KEEP_LOCAL:]:
            f.unlink(missing_ok=True)
    except OSError:
        pass


async def run_backup(to=None, reason: str = "خودکار") -> str:
    """بکاپ می‌سازه و برای ادمین‌ها (یا لیست to) می‌فرسته؛ متن نتیجه رو برمی‌گردونه"""
    if backup_lock.locked():
        return "⏳ یه بکاپ دیگه در حال ساخته شدنه."
    async with backup_lock:
        try:
            save_users(); save_subs(); save_codes()
        except Exception:
            pass
        files, st = await asyncio.to_thread(build_backup_zips, BACKUP_DIR, "")
        targets = list(to) if to else list(MAKER_ADMINS)
        size = sum(f.stat().st_size for f in files)
        when = time.strftime("%Y-%m-%d %H:%M")
        sent = 0
        for aid in targets:
            for i, f in enumerate(files, 1):
                cap = (f"💾 بکاپ سلف‌ساز ({reason})\n🕐 {when}\n👥 {st['users']} کاربر • 📄 {st['files']} فایل • "
                       f"📦 {size / 1048576:.1f}MB" + (f"\nبخش {i} از {len(files)}" if len(files) > 1 else "")
                       + "\n\nبرای بازگردانی: پنل مدیریت ← 💾 بکاپ ← 📥 بارگذاری بکاپ (یا همین فایل رو برای ربات بفرست).")
                try:
                    await bot.send_file(aid, str(f), caption=cap, force_document=True)
                    sent += 1
                except Exception as e:
                    print(f"بکاپ برای {aid}: {e}")
        backup_meta["last"] = time.time()
        save_backup_meta()
        await asyncio.to_thread(_bk_prune_local)
        return f"✅ بکاپ فرستاده شد ({st['users']} کاربر، {len(files)} فایل، {size / 1048576:.1f}MB)" if sent else "❌ ارسال بکاپ ناموفق بود (ادمینی تنظیم نشده یا ربات رو استارت نکرده)."


async def backup_loop():
    while True:
        await asyncio.sleep(60)
        try:
            if backup_meta.get("auto", True):
                hrs = max(1, int(backup_meta.get("hours", 24) or 24))
                if time.time() - float(backup_meta.get("last", 0) or 0) >= hrs * 3600:
                    await run_backup(reason="خودکار")
        except Exception as e:
            print(f"بکاپ خودکار: {e}")


def adm_bk_view():
    last = backup_meta.get("last") or 0
    last_t = time.strftime("%Y-%m-%d %H:%M", time.localtime(last)) if last else "هنوز نشده"
    auto = backup_meta.get("auto", True)
    hrs = int(backup_meta.get("hours", 24) or 24)
    text = ("💾 بکاپ و بازیابی\n\n"
            f"🕐 آخرین بکاپ: {last_t}\n"
            f"⏱ بکاپ خودکار: {'روشن ✅ (هر ' + str(hrs) + ' ساعت)' if auto else 'خاموش ❌'}\n\n"
            "📦 شامل: کاربران، اشتراک‌ها، کدها، رنگ‌ها، ایموجی‌ها + سشن و تنظیمات هر سلف\n"
            "⚠️ فایل بکاپ شامل سشن اکانت‌هاست؛ هر کی داشته باشه به اکانت‌ها دسترسی داره. فقط توی پیوی خودت نگهش دار.")
    kb = [[ibtn("📤 بکاپ همین الان", b"adm:bkgo"), ibtn("📥 بارگذاری بکاپ", b"adm:bkrest")],
          [ibtn(("🟢 بکاپ خودکار: روشن" if auto else "🔴 بکاپ خودکار: خاموش"), b"adm:bkauto")],
          [ibtn(("✅ " if hrs == h else "") + f"{h}h", f"adm:bkhrs:{h}".encode()) for h in (6, 12, 24, 48)],
          [ibtn("🏠 پنل", b"adm:home")]]
    return text, kb


def _bk_validate_zip(path: Path):
    """(manifest|None، پیام خطا)"""
    if not zipfile.is_zipfile(path):
        return None, "فایل zip معتبر نیست."
    try:
        with zipfile.ZipFile(path) as z:
            total = 0
            man = None
            for info in z.infolist():
                if info.is_dir():
                    continue
                if not bk_entry_ok(info.filename):
                    return None, f"فایل ناشناخته توی بکاپ: {info.filename[:60]}"
                if info.file_size > BK_MAX_ENTRY:
                    return None, "یه فایل داخل بکاپ بیش‌ازحد بزرگه."
                total += info.file_size
                if total > BK_MAX_TOTAL:
                    return None, "حجم بکاپ بیش‌ازحد بزرگه."
            if "manifest.json" not in z.namelist():
                return None, "این بکاپِ سلف‌ساز نیست (manifest نداره)."
            man = json.loads(z.read("manifest.json").decode("utf-8"))
            if man.get("app") != "selfmaker-backup":
                return None, "این بکاپِ سلف‌ساز نیست."
            return man, ""
    except Exception as e:
        return None, f"خوندن فایل ناموفق بود: {e}"


async def backup_receive(event, uid: int):
    """فایل بکاپی که ادمین فرستاده رو می‌گیره و منتظر تأییدش می‌مونه"""
    pend = restore_pending.setdefault(uid, {"files": [], "dir": DATA_DIR / "restore_tmp" / str(uid), "info": {}})
    pend["dir"].mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w.\-]", "_", event.file.name or "backup.zip")[:80]
    path = pend["dir"] / name
    msg = await event.reply("⏬ در حال دریافت و بررسی فایل...")
    try:
        await event.download_media(file=str(path))
    except Exception as e:
        await msg.edit(f"❌ دریافت فایل ناموفق بود: {e}")
        return
    man, err = await asyncio.to_thread(_bk_validate_zip, path)
    if err:
        path.unlink(missing_ok=True)
        await msg.edit(f"❌ {err}")
        return
    if path not in pend["files"]:
        pend["files"].append(path)
    pend["info"] = man
    parts = int(man.get("parts", 1) or 1)
    got = len(pend["files"])
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(man.get("time", 0)))
    text = (f"📦 بکاپ دریافت شد\n🕐 تاریخ بکاپ: {when}\n👥 کاربران: {man.get('users')}\n"
            f"🧩 بخش‌های دریافتی: {got} از {parts}\n\n"
            + ("⚠️ بخش‌های دیگه‌ی بکاپ رو هم بفرست و بعد تأیید کن.\n\n" if got < parts else "")
            + "کدوم بازیابی؟\n"
              "• ✅ کامل: کاربران، اشتراک‌ها، کدها، سشن‌ها و تنظیمات سلف‌ها (فقط اطلاعاتِ توی بکاپ جایگزین میشه؛ بقیه‌ی کاربرا دست‌نخورده می‌مونن)\n"
              "• ⚙️ فقط تنظیمات: فقط تنظیماتِ سلفِ کاربرای فعلی (بدون سشن و بدون دست زدن به اشتراک‌ها)\n\n"
              "🛡 قبل از اعمال، یه کپیِ امنیتی از وضعیت فعلی روی سرور ذخیره میشه.")
    kb = [[ibtn("✅ بازیابی کامل", b"adm:bkapply:full"), ibtn("⚙️ فقط تنظیمات", b"adm:bkapply:set")],
          [ibtn("🗑 لغو", b"adm:bkcancel")]]
    await msg.edit(text, buttons=kb)


def _bk_apply_sync(files, mode: str, targets_filter):
    """نوشتن فایل‌ها (توی thread). خروجی: آمار"""
    entries: dict = {}
    for zp in files:
        with zipfile.ZipFile(zp) as z:
            for info in z.infolist():
                if not info.is_dir() and bk_entry_ok(info.filename) and info.filename != "manifest.json":
                    entries[info.filename] = zp
    res = {"users": set(), "files": 0, "json": []}
    cache: dict = {}

    def read(name):
        zp = entries[name]
        if zp not in cache:
            cache[zp] = zipfile.ZipFile(zp)
        return cache[zp].read(name)

    try:
        for name in sorted(entries):
            m = _BK_USER_RE.match(name)
            if not m:
                continue
            u, fn = m.group(1), m.group(2)
            if not targets_filter(u):
                continue
            if mode == "set" and not fn.endswith(".json"):
                continue
            d = user_dir(int(u))
            if mode == "full" and ".session" in fn:
                for old in d.glob(fn + "*"):
                    old.unlink(missing_ok=True)
            tmp = d / (fn + ".restore")
            tmp.write_bytes(read(name))
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, d / fn)
            res["users"].add(u)
            res["files"] += 1
        if mode == "full":
            for fn in BK_TOP:
                if fn in entries:
                    res["json"].append((fn, json.loads(read(fn).decode("utf-8"))))
    finally:
        for z in cache.values():
            z.close()
    return res


async def backup_apply(uid: int, mode: str) -> str:
    pend = restore_pending.get(uid)
    if not pend or not pend["files"]:
        return "فایل بکاپی منتظر نیست. دوباره بفرست."
    files = list(pend["files"])
    # کپی امنیتی از وضعیت فعلی
    try:
        save_users(); save_subs(); save_codes()
        await asyncio.to_thread(build_backup_zips, BACKUP_DIR, "pre_restore")
        await asyncio.to_thread(_bk_prune_local)
    except Exception as e:
        print(f"کپی امنیتی: {e}")
    # کاربرانی که توی بکاپ هستن
    uids = set()
    for zp in files:
        try:
            with zipfile.ZipFile(zp) as z:
                for n in z.namelist():
                    m = _BK_USER_RE.match(n)
                    if m:
                        uids.add(m.group(1))
        except Exception:
            pass
    if mode == "set":
        uids = {u for u in uids if u in users}
    was_running = {u for u in uids if int(u) in procs}
    for u in uids:
        try:
            await stop_self(int(u))
        except Exception as e:
            print(f"توقف {u}: {e}")
    try:
        res = await asyncio.to_thread(_bk_apply_sync, files, mode, lambda u: u in uids)
    except Exception as e:
        for u in was_running:
            start_self(int(u))
        return f"❌ بازیابی ناموفق بود: {e}"
    if mode == "full":
        for fn, data in res["json"]:
            if not isinstance(data, dict):
                continue
            if fn == "users.json":
                users.update(data)
                save_users()
            elif fn == "subs.json":
                subs.update(data)
                save_subs()
            elif fn == "codes.json":
                codes.update(data)
                save_codes()
            elif fn == "pay.json":
                pay_cfg.update(data)
                save_pay()
            elif fn == "orders.json":
                orders.update(data)
                save_orders()
            elif fn == "vip.json":
                vip_state["allowed"] = list(dict.fromkeys(vip_state["allowed"] + list(data.get("allowed", []))))
                vip_state["pending"].update(data.get("pending", {}))
                save_vip()
            elif fn == "emoji.json":
                emoji_map.update(data)
                save_emoji()
            elif fn == "colors.json":
                _save(COLORS_FILE, data)
                load_colors()
    # روشن کردن دوباره‌ی سلف‌ها
    started = 0
    for u in sorted(uids):
        ud = users.get(u) or {}
        should = (u in was_running) if mode == "set" else (ud.get("enabled", True) and not ud.get("invalid") and not is_expired(int(u)))
        if should:
            start_self(int(u))
            started += 1
            await asyncio.sleep(2)
    shutil.rmtree(pend["dir"], ignore_errors=True)
    restore_pending.pop(uid, None)
    return (f"✅ بازیابی {'کامل' if mode == 'full' else 'تنظیمات'} انجام شد\n👥 کاربر: {len(res['users'])}\n📄 فایل: {res['files']}\n"
            f"▶️ سلف روشن‌شده: {started}\n🛡 کپی امنیتیِ قبل از بازیابی توی پوشه‌ی backups روی سرور هست.")


def sync_phones() -> int:
    """شماره‌ی کاربرانی که قبل از ذخیره‌ی شماره ساخته شدن رو از فایل me.json می‌خونه که خودِ سلف (با نسخه‌ی جدید) موقع روشن شدن می‌نویسه"""
    n = 0
    for k, v in users.items():
        try:
            f = user_dir(int(k)) / "me.json"
            if not f.exists() or (v.get("phone") and v.get("tg_username")):
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        ph = re.sub(r"\D", "", str(d.get("phone") or ""))
        if ph and not v.get("phone"):
            v["phone"] = "+" + ph
            n += 1
        if d.get("username") and not v.get("tg_username"):
            v["tg_username"] = str(d["username"])
    if n:
        save_users()
    return n


async def housekeeping_loop():
    """لغو لاگین‌های نیمه‌کاره + خاموش کردن سلفِ اشتراک‌تمام‌شده + هشدار یک روز قبل از انقضا"""
    while True:
        await asyncio.sleep(60)
        now = time.time()
        try:
            sync_phones()
        except Exception as e:
            print(f"sync_phones: {e}")
        for uid, L in list(logins.items()):
            if now - L.get("ts", 0) > LOGIN_TIMEOUT and not L.get("busy"):
                await drop_login(uid)
                try:
                    await bot.send_message(uid, "⌛ زمان ورود تموم شد؛ دوباره /start", buttons=main_kb(uid))
                except Exception:
                    pass
        for k, u in list(users.items()):
            uid = int(k)
            if is_admin(uid):
                continue
            left = subs.get(k, 0) - now
            try:
                if left <= 0 and not u.get("expired"):
                    await stop_self(uid)
                    u.update(enabled=False, expired=True)
                    save_users()
                    await bot.send_message(uid, "⛔️ اشتراکت تموم شد و سلف خاموش شد.\n" + renew_hint(), buttons=main_kb(uid))
                elif 0 < left < 86400 and not u.get("warned"):
                    u["warned"] = True
                    save_users()
                    await bot.send_message(uid, f"⏰ فقط {fmt_dur(left)} از اشتراکت مونده.\n" + renew_hint())
            except Exception as e:
                print(f"[{uid}] اعلان اشتراک: {e}")


async def main():
    if not BOT_TOKEN or not API_ID or not API_HASH:
        print("ERROR: set MAKER_BOT_TOKEN, MAKER_API_ID and MAKER_API_HASH (see config.env)")
        return
    await bot.start(bot_token=BOT_TOKEN)
    global BOT_USERNAME
    BOT_USERNAME = (await bot.get_me()).username or ""
    load_all()
    load_owner_cfg()
    load_backup_meta()
    asyncio.create_task(resource_loop())
    asyncio.create_task(housekeeping_loop())
    asyncio.create_task(backup_loop())
    try:
        for k, u in list(users.items()):
            if u.get("enabled", True) and not u.get("invalid") and not is_expired(int(k)):
                start_self(int(k))
                await asyncio.sleep(2)          # شروع تدریجی تا تلگرام محدود نکنه
        print(f"Self Maker bot is running. Users: {len(users)}")
        await bot.run_until_disconnected()
    finally:
        await stop_all()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
