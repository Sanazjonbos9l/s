"""
قابلیت‌های تکمیلی سلف (Telethon). کنار mozi.py قرار می‌گیره.
وصل شدن:  plus.setup(globals())  و در ابتدای handler:  if await plus.pre_handler(event): return
"""
import asyncio
import base64
import gc
import hashlib
import hmac
import html as _html
import io
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from collections import OrderedDict

from telethon import events, functions, types

M: dict = {}          # globals فایل mozi.py
client = None
CFG_FILE = "plus_settings.json"

cfg = {
    "format": "off", "typing": False, "autotr": "off", "dot": False,
    "premium": False, "emoji_pack": "", "autodel": 0, "enc_key": "",
    "sec_on": False, "sec_text": "سلام 👋 پیامت رسید، به‌زودی جواب می‌دم.", "sec_hours": 12,
    "seen": "off",
    "locks": {}, "allowed": [],
    "filters": [], "filter_on": True,
    "fjoin": "",
    "react": {},          # {chat_id: emoji}
    "mention": False,
    "comments": {},       # {channel_id: text}
    "actions": {},        # {chat_id: name}
}

LOCK_NAMES = {"همه": "all", "پیوی": "all", "متن": "text", "عکس": "photo", "ویدیو": "video", "ویس": "voice",
              "استیکر": "sticker", "گیف": "gif", "فایل": "file", "آهنگ": "audio", "لینک": "link",
              "فوروارد": "forward", "مسیج": "round"}
FORMATS = {"بولد": "bold", "اسپویلر": "spoiler", "کد": "code", "زیرخط": "underline",
           "bold": "bold", "spoiler": "spoiler", "code": "code", "underline": "underline"}
TR_CODES = {"انگلیسی": "en", "روسی": "ru", "چینی": "zh-CN", "عربی": "ar", "ترکی": "tr", "فارسی": "fa",
            "en": "en", "ru": "ru", "zh": "zh-CN", "ar": "ar", "tr": "tr", "fa": "fa"}
ACTIONS = {"تایپ": "typing", "بازی": "game", "ویس": "record-audio", "ویدیو": "record-video",
           "عکس": "photo", "فایل": "document", "مسیج": "record-round"}
ON, OFF = ("روشن", "on"), ("خاموش", "off")


def log(*a):
    M.get("print", print)(*a)


def save():
    try:
        tmp = CFG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, CFG_FILE)
    except Exception as e:
        log(f"plus save: {e}")


def load():
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        log(f"plus load: {e}")


def u16len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def norm(s: str) -> str:
    return M["normalize"](s or "") if "normalize" in M else (s or "").replace("\u200c", " ").strip()


def digits(s: str) -> str:
    return (s or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


async def say(event, text: str):
    await event.edit(text, parse_mode=None)


_tasks: set = set()


def spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return t


def throttled(store: OrderedDict, key, seconds: float) -> bool:
    now = time.time()
    if now - store.get(key, 0) < seconds:
        return True
    store[key] = now
    store.move_to_end(key)
    while len(store) > 2000:
        store.popitem(last=False)
    return False


# ---------------------------------------------------------------- رمزنگاری (11)
def _kdf(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000, 64)


def _stream(key: bytes, n: int) -> bytes:
    out, i = bytearray(), 0
    while len(out) < n:
        out += hmac.new(key, i.to_bytes(8, "big"), hashlib.sha256).digest()
        i += 1
    return bytes(out[:n])


def encrypt(text: str, password: str) -> str:
    salt = secrets.token_bytes(16)
    k = _kdf(password, salt)
    data = text.encode()
    c = bytes(a ^ b for a, b in zip(data, _stream(k[:32], len(data))))
    tag = hmac.new(k[32:], salt + c, hashlib.sha256).digest()[:16]
    return "MZ1:" + base64.urlsafe_b64encode(salt + tag + c).decode()


def decrypt(token: str, password: str) -> str:
    token = token.strip()
    if not token.startswith("MZ1:"):
        raise ValueError("این متن رمز سلف نیست")
    raw = base64.urlsafe_b64decode(token[4:].encode())
    salt, tag, c = raw[:16], raw[16:32], raw[32:]
    k = _kdf(password, salt)
    if not hmac.compare_digest(tag, hmac.new(k[32:], salt + c, hashlib.sha256).digest()[:16]):
        raise ValueError("کلید اشتباهه یا متن دستکاری شده")
    return bytes(a ^ b for a, b in zip(c, _stream(k[:32], len(c)))).decode()


# ---------------------------------------------------------------- شبکه
def _get(url: str, timeout: int = 15, limit: int = 8_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (MoziSelf)", "Accept-Language": "fa,en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def _get_json(url: str):
    return json.loads(_get(url).decode("utf-8", "ignore"))


# ---------------------------------------------------------------- نرخ (16)
FX = {  # اسم: (کلید tgju, واحد, اسم‌های دیگه)
    "دلار": ("price_dollar_rl", "rial", ["usd"]), "یورو": ("price_eur", "rial", ["eur"]),
    "پوند": ("price_gbp", "rial", ["gbp"]), "درهم": ("price_aed", "rial", ["aed"]),
    "لیر": ("price_try", "rial", ["try"]), "طلا": ("geram18", "rial", ["طلای 18", "طلا 18"]),
    "مثقال": ("mesghal", "rial", []), "سکه": ("sekee", "rial", ["سکه امامی"]),
    "نیم سکه": ("nim", "rial", []), "ربع سکه": ("rob", "rial", []),
    "تتر": ("crypto-tether-irr", "rial", ["usdt"]),
    "بیتکوین": ("crypto-bitcoin", "usd", ["بیت کوین", "btc"]),
    "اتریوم": ("crypto-ethereum", "usd", ["eth"]), "ترون": ("crypto-tron", "usd", ["trx"]),
    "انس": ("ons", "usd", ["انس طلا"]),
}
FX_ALIAS = {a: n for n, v in FX.items() for a in [n] + v[2]}
_fx_cache = {"t": 0.0, "d": {}}


def _fx_load_sync() -> dict:
    if _fx_cache["d"] and time.time() - _fx_cache["t"] < 45:
        return _fx_cache["d"]
    last = None
    for host in ("call1", "call2", "call3"):
        try:
            d = _get_json(f"https://{host}.tgju.org/ajax.json").get("current") or {}
            if d:
                _fx_cache.update(t=time.time(), d=d)
                return d
        except Exception as e:
            last = e
    raise RuntimeError(f"سرویس نرخ در دسترس نیست ({last})")


def fx_text(data: dict, name: str, qty: float = 1.0) -> str:
    key, unit, _ = FX[name]
    row = data.get(key) or {}
    try:
        p = float(str(row.get("p", "")).replace(",", ""))
    except ValueError:
        return f"• {name}: در دسترس نیست"
    val = p / 10 if unit == "rial" else p
    u = "تومان" if unit == "rial" else "دلار"
    line = f"• {name}: {val:,.0f} {u}" if val >= 1000 else f"• {name}: {val:,.4g} {u}"
    if qty != 1:
        line += f"\n  {qty:g} × {name} = {val * qty:,.2f} {u}".replace(".00 ", " ")
    return line


# ---------------------------------------------------------------- لوگو و استیکر (18 و 19)
PALETTES = [((15, 32, 39), (44, 83, 100), (255, 255, 255)), ((131, 58, 180), (253, 29, 29), (255, 255, 255)),
            ((0, 0, 0), (40, 40, 40), (255, 204, 0)), ((17, 153, 142), (56, 239, 125), (255, 255, 255)),
            ((252, 70, 107), (63, 94, 251), (255, 255, 255)), ((255, 153, 102), (255, 94, 98), (40, 10, 10)),
            ((35, 7, 77), (204, 83, 51), (255, 240, 200)), ((238, 238, 238), (200, 200, 210), (20, 20, 30)),
            ((0, 4, 40), (0, 78, 146), (0, 240, 255)), ((55, 59, 68), (66, 134, 244), (255, 255, 255))]
STYLES = ("ساده", "سایه", "دورخط", "قاب", "نئون")
LOGO_COUNT = len(PALETTES) * len(STYLES)


def _font(size: int):
    from PIL import ImageFont
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("MOZI_FONT"), os.path.join(here, "font.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/tahomabd.ttf",
              "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"):
        if p and os.path.exists(p):
            return ImageFont.truetype(p, size)
    raise RuntimeError("فونت پیدا نشد؛ یه فونت فارسی با اسم font.ttf کنار mozi.py بذار")


def _shape(text: str):
    """(متن آماده‌ی رسم، آرگومان‌های اضافه‌ی Pillow)"""
    if not re.search(r"[\u0600-\u06ff]", text):
        return text, {}
    from PIL import features
    if features.check("raqm"):
        return text, {"direction": "rtl", "language": "fa"}
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text)), {}
    except ImportError:
        raise RuntimeError("برای متن فارسی: pip install arabic-reshaper python-bidi")


def make_logo(text: str, n: int) -> bytes:
    from PIL import Image, ImageDraw, ImageFilter
    n = (n - 1) % LOGO_COUNT
    c1, c2, fg = PALETTES[n % len(PALETTES)]
    style = STYLES[n // len(PALETTES)]
    W = H = 800
    grad = Image.new("RGB", (1, H))
    for y in range(H):
        grad.putpixel((0, y), tuple(int(a + (b - a) * y / H) for a, b in zip(c1, c2)))
    img = grad.resize((W, H))
    d = ImageDraw.Draw(img)
    s, kw = _shape(text)
    size = 200
    while size > 20:
        font = _font(size)
        box = d.textbbox((0, 0), s, font=font, **kw)
        if box[2] - box[0] <= W - 120 and box[3] - box[1] <= H - 200:
            break
        size -= 6
    xy = ((W - (box[2] - box[0])) / 2 - box[0], (H - (box[3] - box[1])) / 2 - box[1])
    if style == "سایه":
        d.text((xy[0] + 8, xy[1] + 8), s, font=font, fill=(0, 0, 0), **kw)
    if style == "نئون":
        glow = Image.new("RGBA", (W, H))
        ImageDraw.Draw(glow).text(xy, s, font=font, fill=fg + (255,), **kw)
        glow = glow.filter(ImageFilter.GaussianBlur(14))
        img.paste(glow, (0, 0), glow)
        d = ImageDraw.Draw(img)
    extra = {"stroke_width": 6, "stroke_fill": (0, 0, 0) if sum(fg) > 300 else (255, 255, 255)} if style == "دورخط" else {}
    d.text(xy, s, font=font, fill=fg, **kw, **extra)
    if style == "قاب":
        d.rounded_rectangle((35, 35, W - 35, H - 35), radius=45, outline=fg, width=9)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def image_to_sticker(raw: bytes) -> bytes:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 40_000_000
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    k = 512 / max(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "WEBP", quality=90)
    return out.getvalue()


def text_to_sticker(text: str, name: str) -> bytes:
    from PIL import Image, ImageDraw
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    font, small = _font(30), _font(24)
    lines = []
    for para in text[:500].split("\n"):
        cur = ""
        for w in para.split(" "):
            while probe.textlength(w, font=font) > 440:      # کلمه‌ی خیلی بلند
                cut = len(w)
                while cut > 1 and probe.textlength(w[:cut], font=font) > 440:
                    cut -= 1
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(w[:cut])
                w = w[cut:]
            t = (cur + " " + w).strip()
            if cur and probe.textlength(t, font=font) > 440:
                lines.append(cur)
                cur = w
            else:
                cur = t
        lines.append(cur)
    lines = lines[:9]
    h = 90 + 44 * len(lines)
    im = Image.new("RGBA", (512, h))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 511, h - 1), radius=32, fill=(30, 38, 52, 245))
    for i, (line, f, color) in enumerate([(name[:28], small, (110, 190, 255))] + [(x, font, (255, 255, 255)) for x in lines]):
        s, kw = _shape(line)
        y = 18 if i == 0 else 62 + 44 * (i - 1)
        if re.search(r"[\u0600-\u06ff]", line):
            d.text((482 - d.textlength(s, font=f, **kw), y), s, font=f, fill=color, **kw)
        else:
            d.text((30, y), s, font=f, fill=color, **kw)
    out = io.BytesIO()
    im.save(out, "PNG")
    return image_to_sticker(out.getvalue())


# ---------------------------------------------------------------- جستجو (21)
def _wiki_sync(q: str) -> list:
    out = []
    for lang in (("fa", "en") if re.search(r"[\u0600-\u06ff]", q) else ("en", "fa")):
        url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": q, "srlimit": 4, "format": "json"})
        for r in _get_json(url).get("query", {}).get("search", []):
            snip = _html.unescape(re.sub(r"<[^>]+>", "", r.get("snippet", "")))
            link = f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(r["title"].replace(" ", "_"))
            out.append((r["title"], snip, link))
        if out:
            break
    return out


# ---------------------------------------------------------------- بکاپ HTML (26)
def build_html(title: str, rows: list) -> bytes:
    e = _html.escape
    body = "".join(
        f'<div class="m {"o" if r["out"] else "i"}"><b>{e(r["name"])}</b>'
        f'<p>{e(r["text"])}</p><small>{e(r["time"])}{" • " + e(r["media"]) if r["media"] else ""}</small></div>'
        for r in rows)
    return (f'<!doctype html><html dir="rtl" lang="fa"><meta charset="utf-8"><title>{e(title)}</title><style>'
            'body{font-family:Tahoma,sans-serif;background:#0e1621;color:#fff;max-width:760px;margin:auto;padding:16px}'
            '.m{background:#182533;border-radius:12px;padding:8px 12px;margin:8px 0}.o{background:#2b5278}'
            'p{white-space:pre-wrap;margin:4px 0;unicode-bidi:plaintext}small{opacity:.6}</style>'
            f'<h2>{e(title)}</h2>{body}</html>').encode()


async def backup_chat(chat, limit: int) -> int:
    ent = await client.get_entity(chat)
    title = getattr(ent, "title", None) or " ".join(
        x for x in (getattr(ent, "first_name", None), getattr(ent, "last_name", None)) if x) or str(chat)
    rows, names = [], {}
    async for m in client.iter_messages(ent, limit=limit):
        if getattr(m, "action", None) or getattr(getattr(m, "media", None), "ttl_seconds", None):
            continue
        sid = m.sender_id
        if sid not in names:
            s = await m.get_sender()
            names[sid] = (getattr(s, "title", None) or getattr(s, "first_name", None) or str(sid)) if s else str(sid)
        rows.append({"out": bool(m.out), "name": names[sid], "text": m.raw_text or "",
                     "media": M["_media_kind"](m) if m.media else "",
                     "time": M["_fmt_dt"](m.date.replace(tzinfo=None))})
    rows.reverse()
    f = io.BytesIO(build_html(title, rows))
    f.name = f"backup_{getattr(ent, 'id', 'chat')}.html"
    await client.send_file("me", f, caption=f"💾 بکاپ «{title}» — {len(rows)} پیام", force_document=True, parse_mode=None)
    return len(rows)


# ---------------------------------------------------------------- عضویت (41)
_CONFIRM_RE = re.compile(r"^(عضوشدم|عضوشدمفعالسازی|تاییدعضویت|تأییدعضویت|بررسیعضویت|عضوهستم|ijoined|checkmembership)$")


def join_target(url: str):
    """فقط لینک خودِ تلگرام: ('invite', hash) یا ('public', username) ؛ لینک ربات و استارت رد میشه"""
    u = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    if u.scheme == "tg":
        return None
    if (u.hostname or "").lower() not in ("t.me", "telegram.me") or u.query:
        return None
    parts = [p for p in u.path.split("/") if p]
    if not parts:
        return None
    if parts[0].startswith("+"):
        return ("invite", parts[0][1:])
    if parts[0] == "joinchat" and len(parts) == 2:
        return ("invite", parts[1])
    if len(parts) == 1 and re.fullmatch(r"[A-Za-z]\w{3,31}", parts[0]) and not parts[0].lower().endswith("bot"):
        return ("public", parts[0])
    return None


async def join_from_prompt(prompt) -> str:
    buttons = [b for row in (prompt.buttons or []) for b in row]
    targets = [t for t in (join_target(getattr(b.button, "url", "") or "") for b in buttons) if t][:8]
    if not targets:
        return "دکمه‌ی عضویتی توی این پیام نبود."
    ok = fail = 0
    for kind, val in targets:
        try:
            if kind == "invite":
                await client(functions.messages.ImportChatInviteRequest(val))
            else:
                await client(functions.channels.JoinChannelRequest(val))
            ok += 1
        except Exception as e:
            name = type(e).__name__
            if name == "UserAlreadyParticipantError":
                ok += 1
            else:
                fail += 1
                log(f"join {val}: {name}")
                if "Flood" in name:
                    break
        await asyncio.sleep(random.uniform(4, 7))
    if ok and not fail:
        for b in buttons:
            if getattr(b.button, "data", None) and _CONFIRM_RE.match(re.sub(r"[\W_]+", "", (b.text or "").casefold())):
                await b.click()
                break
    return f"عضویت: {ok} موفق، {fail} ناموفق."


# ---------------------------------------------------------------- انیمیشن (44)
def animation_frames(kind: str) -> list:
    if kind == "قلب":
        return [f"{h}" for h in "❤️ 🧡 💛 💚 💙 💜 🤎 🖤 🤍 💖 ❤️".split()]
    if kind == "ماتریکس":
        return ["\n".join("".join(random.choice("01") for _ in range(16)) for _ in range(6)) for _ in range(10)] + ["✅ MATRIX"]
    if kind == "لاو":
        word = "I ❤️ YOU"
        return [word[:i] for i in (1, 3, 6, 8, len(word))] + ["💖 I ❤️ YOU 💖"]
    return []


async def animate(event, frames: list):
    for f in frames:
        try:
            await event.edit(f, parse_mode=None)
        except Exception as e:
            log(f"anim: {e}")
            return
        await asyncio.sleep(0.8)


# ---------------------------------------------------------------- وضعیت چت (37)
_action_tasks: dict = {}


async def _action_loop(chat_id: int, name: str):
    try:
        while True:
            try:
                async with client.action(chat_id, name):
                    await asyncio.sleep(60)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log(f"action {chat_id}: {e}")
                await asyncio.sleep(60)
    except asyncio.CancelledError:
        pass


def set_action(chat_id: int, name):
    t = _action_tasks.pop(chat_id, None)
    if t:
        t.cancel()
    cfg["actions"].pop(str(chat_id), None)
    if name:
        cfg["actions"][str(chat_id)] = name
        _action_tasks[chat_id] = asyncio.create_task(_action_loop(chat_id, name))


# ---------------------------------------------------------------- دستورها
HELP = """✨ قابلیت‌های جدید
━━━━━━━━━━━━━━━
📝 متن
قالب بولد|اسپویلر|کد|زیرخط|خاموش
تایپ روشن|خاموش
مترجم انگلیسی|روسی|چینی|خاموش  (ترجمه‌ی خودکار پیام خودت)
ترجمه fa  (ریپلای)
نقطه روشن|خاموش  (.نقطه خاموش همیشه کار می‌کنه)
ایموجی پک <لینک پک>  |  ایموجی روشن|خاموش  (اکانت پرمیوم)
رمزکلید <کلید>  |  رمز <متن>  |  رمزگشایی (ریپلای)

🧰 ابزار
هوش <سوال>
نرخ  |  نرخ دلار 100
آهنگ <اسم>
لوگو <متن>  |  لوگو 12 <متن>
استیکر (ریپلای)  |  گیف (ریپلای روی ویدیو)
جستجو <متن>  |  تصویر <متن>
پینگ  |  آیدی (ریپلای یا همین چت)
بکاپ چت [تعداد]  |  بکاپ پیوی

📩 پیوی و خودکارسازی
منشی روشن|خاموش  |  منشی متن <متن>  |  منشی فاصله 12
سین روشن|پیوی|گروه|خاموش
قفل پیوی|متن|عکس|ویدیو|ویس|استیکر|گیف|فایل|آهنگ|لینک|فوروارد|مسیج روشن|خاموش
مجاز (ریپلای یا داخل پیوی)  |  مجاز حذف
فیلتر اضافه|حذف <کلمه>  |  فیلتر لیست|روشن|خاموش
عضویت پیوی @channel|خاموش
ریاکشن 👍  |  ریاکشن خاموش  (برای همین چت)
تگ روشن|خاموش
کامنت اضافه @channel <متن>  |  کامنت حذف @channel  |  کامنت لیست
اکشن تایپ|بازی|ویس|ویدیو|عکس|فایل|مسیج|خاموش

🎮 دیگر
عضو (ریپلای روی پیام عضویت اجباریِ ربات)
انیمیشن قلب|ماتریکس|لاو
امکانات (همین راهنما)  |  امکانات وضعیت"""


def status_text() -> str:
    yn = lambda v: "✅" if v else "❌"
    locks = ", ".join(k for k, v in cfg["locks"].items() if v) or "❌"
    return (f"📊 قابلیت‌های جدید\nقالب: {cfg['format']}\nتایپ: {yn(cfg['typing'])}\nمترجم: {cfg['autotr']}\n"
            f"نقطه: {yn(cfg['dot'])}\nایموجی پرمیوم: {yn(cfg['premium'])}\nحذف خودکار: {cfg['autodel'] or '❌'}\n"
            f"منشی: {yn(cfg['sec_on'])}\nسین: {cfg['seen']}\nقفل‌ها: {locks}\nفیلتر: {yn(cfg['filter_on'])} ({len(cfg['filters'])} کلمه)\n"
            f"عضویت پیوی: {cfg['fjoin'] or '❌'}\nهشدار تگ: {yn(cfg['mention'])}\nریاکشن: {len(cfg['react'])} چت\n"
            f"کامنت: {len(cfg['comments'])} کانال\nاکشن: {len(cfg['actions'])} چت")


# دستورهایی که فقط خود صاحب اکانت (تایپ داخل چت) اجازه داره؛ منوی شیشه‌ای و /do ادمین رد میشن
OWNER_ONLY = {"بکاپ", "عضو", "قفل", "مجاز", "فیلتر", "عضویت", "منشی", "کامنت", "رمز", "رمزگشایی",
              "رمزکلید", "تگ", "سین", "ریاکشن", "اکشن", "آیدی"}


def _switch(arg: str):
    return True if arg in ON else False if arg in OFF else None


async def command(event, text: str) -> bool:
    """اگه متن یکی از دستورهای جدید بود اجرا میشه و True برمی‌گرده"""
    raw = (text or "").strip()
    parts = raw.split(None, 1)
    if not parts:
        return False
    head = norm(parts[0]).replace(" ", "")
    arg = parts[1].strip() if len(parts) > 1 else ""
    args = norm(arg).split()
    a0 = args[0] if args else ""
    silent = isinstance(event, M.get("_SilentEvent", ()))
    run = _match(event, head, arg, args, a0, norm(arg))
    if run is None:
        return False
    if head in OWNER_ONLY:
        if not silent:
            await asyncio.sleep(0.7)          # فرصت ثبت پیام‌هایی که خود برنامه فرستاده (کلمه / وظیفه / rmg)
        if silent or (event.chat_id, event.id) in _auto_ids:
            run.close()
            if silent:
                await say(event, "🔒 این دستور فقط وقتی خودت توی چت تایپش کنی اجرا میشه.")
            return True
    try:
        await run
    except Exception as e:
        log(f"plus {head}: {e}")
        try:
            await say(event, f"❌ {str(e)[:300]}")
        except Exception:
            pass
    save()
    return True


def _match(event, head, arg, args, a0, narg):
    """فقط تشخیص می‌ده؛ coroutine برمی‌گردونه یا None (تا پیام‌های عادی دستور حساب نشن)"""
    sw = _switch(a0) if len(args) == 1 else None

    def reply(msg):
        return say(event, msg)

    def toggle(key, label):
        cfg[key] = sw
        return reply(f"{label} {'روشن شد ✅' if sw else 'خاموش شد ❌'}")

    async def later(fn):
        await fn()

    if head == "امکانات" and (not args or a0 == "وضعیت"):
        return M["send_help"](event, True, status_text() if args else HELP)
    if head == "قالب" and len(args) == 1 and (a0 in FORMATS or a0 in OFF):
        async def f():
            cfg["format"] = FORMATS.get(a0, "off")
            await reply(f"قالب خودکار: {cfg['format']} ✅")
        return f()
    if head in ("تایپ", "نقطه", "منشی", "تگ") and sw is not None:
        key, label = {"تایپ": ("typing", "تایپ تدریجی"), "نقطه": ("dot", "حالت نقطه"),
                      "منشی": ("sec_on", "منشی"), "تگ": ("mention", "هشدار تگ")}[head]
        return later(lambda: toggle(key, label))
    if head == "مترجم" and len(args) == 1 and (a0 in TR_CODES or a0 in OFF):
        async def f():
            cfg["autotr"] = TR_CODES.get(a0, "off")
            await reply(f"ترجمه‌ی خودکار: {cfg['autotr']} ✅")
        return f()
    if head == "ایموجی":
        if sw is not None:
            return later(lambda: toggle("premium", "ایموجی پرمیوم"))
        if a0 == "پک" and len(arg.split()) == 2:
            async def f():
                name = arg.split()[1].rstrip("/").split("/")[-1]
                n = await load_pack(name)
                cfg.update(emoji_pack=name, premium=True)
                await reply(f"{n} ایموجی از پک «{name}» بارگذاری شد ✅")
            return f()
    if head == "رمزکلید" and len(arg.split()) == 1:
        async def f():
            if len(arg) < 6:
                raise ValueError("کلید حداقل ۶ کاراکتر باشه")
            cfg["enc_key"] = arg
            await reply("🔑 کلید رمز ذخیره شد.")
        return f()
    if head in ("رمز", "رمزگشایی"):
        if head == "رمز" and arg:
            async def f():
                if not cfg["enc_key"]:
                    await reply("اول کلید بذار: رمزکلید <کلید>")
                    return
                await reply(await asyncio.to_thread(encrypt, arg, cfg["enc_key"]))
            return f()
        if head == "رمزگشایی" and (arg or event.is_reply):
            async def f():
                r = await event.get_reply_message() if not arg else None
                token = arg or (r.raw_text if r else "")
                plain = await asyncio.to_thread(decrypt, token, cfg["enc_key"])
                await client.send_message("me", "🔓 " + plain, parse_mode=None)   # توی چت نمایش داده نمیشه
                await reply("🔓 متن رمزگشایی‌شده رفت توی Saved Messages")
            return f()
    if head == "حذف" and a0 == "خودکار" and len(args) == 2:
        async def f():
            if args[1] in OFF:
                cfg["autodel"] = 0
                await reply("حذف خودکار خاموش شد ❌")
                return
            m = re.fullmatch(r"(\d+)(s|m|h|ث|د|س)?", digits(args[1]))
            if not m:
                raise ValueError("مثال: حذف خودکار 30s / 5m / 1h")
            sec = int(m.group(1)) * {"s": 1, "ث": 1, "m": 60, "د": 60, "h": 3600, "س": 3600}[m.group(2) or "s"]
            cfg["autodel"] = max(5, min(sec, 86400))
            await reply(f"پیام‌های بعدیت بعد از {cfg['autodel']} ثانیه پاک میشن ✅")
        return f()
    if head == "نرخ" and (not args or FX_ALIAS.get(re.sub(r"\s+[\d.]+$", "", digits(narg)).lower())):
        async def f():
            data = await asyncio.to_thread(_fx_load_sync)
            if not args:
                lines = [fx_text(data, n) for n in ("دلار", "یورو", "طلا", "سکه", "تتر", "بیتکوین")]
            else:
                s = digits(narg)
                q = re.search(r"\s+([\d.]+)$", s)
                name = FX_ALIAS[(s[:q.start()] if q else s).lower()]
                lines = [fx_text(data, name, float(q.group(1)) if q else 1.0)]
            await reply("💱 نرخ لحظه‌ای (tgju)\n" + "\n".join(lines))
        return f()
    if head in ("آهنگ", "اهنگ") and arg:
        async def f():
            await reply("🎵 در حال جستجو ...")
            for bot in os.environ.get("MOZI_MUSIC_BOTS", "melobot,vkmusic_bot,DeezerMusicBot").split(","):
                try:
                    res = await asyncio.wait_for(client.inline_query(bot.strip(), arg[:64]), 15)
                    for r in res:
                        doc = getattr(r.result, "document", None)
                        if r.result.type in ("audio", "document") and any(
                                isinstance(a, types.DocumentAttributeAudio) and not a.voice for a in getattr(doc, "attributes", [])):
                            await r.click(event.chat_id)
                            await event.delete()
                            return
                except Exception as e:
                    log(f"music {bot}: {e}")
            await reply("آهنگی پیدا نشد ❌")
        return f()
    if head == "لوگو" and arg:
        async def f():
            m = re.match(r"^(\d{1,3})\s+(.+)$", digits(arg), re.S)
            n = int(m.group(1)) if m else random.randint(1, LOGO_COUNT)
            body = arg.split(None, 1)[1] if m else arg
            f_ = io.BytesIO(await asyncio.to_thread(make_logo, body[:40], n))
            f_.name = "logo.png"
            await client.send_file(event.chat_id, f_, caption=f"طرح {(n - 1) % LOGO_COUNT + 1} از {LOGO_COUNT}", parse_mode=None)
            await event.delete()
        return f()
    if head in ("استیکر", "گیف") and not args and event.is_reply:
        return make_sticker(event) if head == "استیکر" else make_gif(event)
    if head == "جستجو" and arg:
        async def f():
            await reply("🔎 در حال جستجو ...")
            res = await asyncio.to_thread(_wiki_sync, arg)
            await reply("\n\n".join(f"🔹 {t}\n{s}…\n{u}" for t, s, u in res)[:3900] if res else "نتیجه‌ای پیدا نشد.")
        return f()
    if head == "تصویر" and arg:
        async def f():
            res = await asyncio.wait_for(client.inline_query("pic", arg), 20)
            if not res:
                await reply("عکسی پیدا نشد.")
                return
            await res[0].click(event.chat_id)
            await event.delete()
        return f()
    if head == "پینگ" and not args:
        async def f():
            t = time.perf_counter()
            await client(functions.PingRequest(ping_id=random.getrandbits(62)))
            await reply(f"🏓 پونگ! {(time.perf_counter() - t) * 1000:.0f} ms")
        return f()
    if head == "آیدی" and not args:
        async def f():
            r = await event.get_reply_message() if event.is_reply else None
            await reply(f"🆔 چت: {event.chat_id}" + (f"\n👤 کاربر: {r.sender_id}" if r else ""))
        return f()
    if head == "بکاپ" and a0 in ("چت", "پیوی") and len(args) <= 2:
        async def f():
            await reply("💾 در حال ساخت بکاپ ...")
            if a0 == "چت":
                lim = int(digits(args[1])) if len(args) == 2 else 500
                n = await backup_chat(event.chat_id, max(1, min(lim, 3000)))
                await reply(f"✅ {n} پیام توی Saved Messages ذخیره شد.")
            else:
                done = 0
                async for d in client.iter_dialogs(limit=200):
                    if d.is_user and not getattr(d.entity, "bot", False) and not getattr(d.entity, "is_self", False) \
                            and d.id not in M.get("TELEGRAM_SERVICE_IDS", ()):
                        await backup_chat(d.entity, 200)
                        done += 1
                        await asyncio.sleep(2)
                        if done >= 10:
                            break
                await reply(f"✅ بکاپ {done} پیوی آخر توی Saved Messages ذخیره شد.")
        return f()
    if head == "منشی" and a0 in ("متن", "فاصله") and len(args) > 1:
        async def f():
            if a0 == "متن":
                cfg["sec_text"] = arg.split(None, 1)[1]
            else:
                cfg["sec_hours"] = max(1, int(digits(args[1])))
            _sec_seen.clear()
            await reply("منشی تنظیم شد ✅")
        return f()
    if head == "سین" and len(args) == 1 and a0 in ("روشن", "خاموش", "پیوی", "گروه"):
        async def f():
            cfg["seen"] = {"روشن": "all", "خاموش": "off", "پیوی": "private", "گروه": "group"}[a0]
            await reply(f"سین خودکار: {cfg['seen']} ✅")
        return f()
    if head == "قفل" and len(args) == 2 and a0 in LOCK_NAMES and _switch(args[1]) is not None:
        async def f():
            cfg["locks"][LOCK_NAMES[a0]] = _switch(args[1])
            await reply(f"قفل {a0}: {args[1]} ✅")
        return f()
    if head == "مجاز" and (not args or (a0 == "حذف" and len(args) == 1)):
        async def f():
            r = await event.get_reply_message() if event.is_reply else None
            uid = r.sender_id if r else (event.chat_id if event.is_private else None)
            if not uid:
                raise ValueError("ریپلای کن یا داخل پیوی بنویس")
            if a0:
                if uid in cfg["allowed"]:
                    cfg["allowed"].remove(uid)
            elif uid not in cfg["allowed"]:
                cfg["allowed"].append(uid)
            await reply("انجام شد ✅")
        return f()
    if head == "فیلتر":
        if sw is not None:
            return later(lambda: toggle("filter_on", "فیلتر کلمات"))
        if args == ["لیست"]:
            return reply("\n".join("• " + w for w in cfg["filters"]) or "فیلتری نیست.")
        if a0 in ("اضافه", "حذف") and len(args) > 1:
            async def f():
                word = narg.split(None, 1)[1].casefold()
                if a0 == "اضافه":
                    if word not in cfg["filters"]:
                        cfg["filters"].append(word)
                elif word in cfg["filters"]:
                    cfg["filters"].remove(word)
                await reply("فیلتر به‌روز شد ✅")
            return f()
    if head == "عضویت" and a0 == "پیوی" and len(arg.split()) == 2:
        async def f():
            v = arg.split()[1]
            if v in OFF:
                cfg["fjoin"] = ""
            else:
                v = "@" + v.rstrip("/").split("/")[-1].lstrip("@")
                await client.get_permissions(v, "me")
                cfg["fjoin"] = v
            _member.clear()
            await reply(f"عضویت اجباری پیوی: {cfg['fjoin'] or 'خاموش'} ✅" + ("\n(اکانتت باید ادمین کانال باشه)" if cfg["fjoin"] else ""))
        return f()
    if head in ("ریاکشن", "ریکشن") and len(args) == 1:
        if a0 in OFF or (len(a0) <= 8 and not any(c.isalnum() for c in a0)):
            async def f():
                if a0 in OFF:
                    cfg["react"].pop(str(event.chat_id), None)
                else:
                    cfg["react"][str(event.chat_id)] = arg
                await reply("ریاکشن خودکار این چت تنظیم شد ✅")
            return f()
    if head == "کامنت":
        if args == ["لیست"]:
            return reply("\n".join(f"{k}: {v}" for k, v in cfg["comments"].items()) or "لیست خالیه.")
        bits = arg.split(None, 2)
        if a0 in ("اضافه", "حذف") and len(bits) >= (3 if a0 == "اضافه" else 2):
            async def f():
                from telethon import utils
                cid = str(utils.get_peer_id(await client.get_entity(
                    int(bits[1]) if bits[1].lstrip("-").isdigit() else bits[1])))
                if a0 == "حذف":
                    cfg["comments"].pop(cid, None)
                else:
                    if cid not in cfg["comments"] and len(cfg["comments"]) >= 3:
                        raise ValueError("حداکثر ۳ کانال")
                    cfg["comments"][cid] = bits[2][:500]
                await reply("کامنت اول به‌روز شد ✅")
            return f()
    if head == "اکشن" and len(args) == 1 and (a0 in ACTIONS or a0 in OFF):
        async def f():
            if a0 in ACTIONS and str(event.chat_id) not in cfg["actions"] and len(cfg["actions"]) >= 5:
                raise ValueError("حداکثر ۵ چت هم‌زمان")
            set_action(event.chat_id, ACTIONS.get(a0))
            await reply(f"اکشن این چت: {a0} ✅")
        return f()
    if head == "عضو" and not args and event.is_reply:
        async def f():
            r = await event.get_reply_message()
            sender = await r.get_sender() if r else None
            if not (event.is_private and sender and getattr(sender, "bot", False)):
                raise ValueError("باید توی پیوی ربات، روی پیام خودِ ربات ریپلای کنی")
            await reply("⏳ در حال عضویت (با فاصله) ...")
            await reply(await join_from_prompt(r))
        return f()
    if head == "انیمیشن" and len(args) == 1 and animation_frames(a0):
        return animate(event, animation_frames(a0))
    return None


async def make_sticker(event):
    r = await event.get_reply_message()
    if not r:
        return
    await say(event, "⏳ ساخت استیکر ...")
    if r.photo or (r.document and (r.file.mime_type or "").startswith("image/")):
        if (r.file.size or 0) > 10_000_000:
            raise ValueError("عکس بزرگ‌تر از ۱۰ مگه")
        data = await asyncio.to_thread(image_to_sticker, await r.download_media(file=bytes))
    elif r.raw_text:
        s = await r.get_sender()
        data = await asyncio.to_thread(text_to_sticker, r.raw_text, getattr(s, "first_name", None) or getattr(s, "title", "") or "")
    else:
        raise ValueError("روی عکس یا متن ریپلای کن")
    f = io.BytesIO(data)
    f.name = "sticker.webp"
    await client.send_file(event.chat_id, f, reply_to=r.id,
                           attributes=[types.DocumentAttributeSticker(alt="✨", stickerset=types.InputStickerSetEmpty())])
    await event.delete()


async def make_gif(event):
    r = await event.get_reply_message()
    if not (r and r.video) or getattr(r.media, "ttl_seconds", None):
        raise ValueError("روی یه ویدیوی معمولی ریپلای کن")
    if (r.file.size or 0) > 30_000_000:
        raise ValueError("ویدیو بزرگ‌تر از ۳۰ مگه")
    if getattr(r, "noforwards", False) or getattr(await event.get_chat(), "noforwards", False):
        raise ValueError("محتوای این چت محافظت شده")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg روی سرور نصب نیست")
    await say(event, "⏳ تبدیل به گیف ...")
    d = tempfile.mkdtemp(prefix="gif_")
    try:
        src = await r.download_media(file=os.path.join(d, "in.mp4"))
        out = os.path.join(d, "out.gif.mp4")
        await asyncio.to_thread(subprocess.run, [
            "ffmpeg", "-y", "-i", src, "-t", "30", "-an", "-vf", "scale='min(480,iw)':-2", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True, capture_output=True, timeout=180)
        await client.send_file(event.chat_id, out, reply_to=r.id, attributes=[types.DocumentAttributeAnimated()], nosound_video=True)
        await event.delete()
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- ایموجی پرمیوم (10)
_emoji_map: dict = {}


async def load_pack(name: str) -> int:
    res = await client(functions.messages.GetStickerSetRequest(types.InputStickerSetShortName(name), hash=0))
    found = {}
    for doc in res.documents:
        for a in doc.attributes:
            if isinstance(a, types.DocumentAttributeCustomEmoji):
                found.setdefault(a.alt.replace("\ufe0f", ""), doc.id)
    if not found:
        raise ValueError("این پک ایموجی پرمیوم نیست")
    _emoji_map.clear()
    _emoji_map.update(found)
    return len(found)


def emoji_entities(text: str) -> list:
    ents, i = [], 0
    keys = sorted(_emoji_map, key=len, reverse=True)
    while i < len(text):
        for k in keys:
            if text.startswith(k, i):
                end = i + len(k)
                if text[end:end + 1] == "\ufe0f":
                    end += 1
                # بخشی از یه ایموجی ترکیبی (ZWJ / رنگ پوست) دست نمی‌خوره
                if text[end:end + 1] == "\u200d" or text[max(0, i - 1):i] == "\u200d" or "\U0001f3fb" <= (text[end:end + 1] or " ") <= "\U0001f3ff":
                    continue
                ents.append(types.MessageEntityCustomEmoji(u16len(text[:i]), u16len(text[i:end]), _emoji_map[k]))
                i = end
                break
        else:
            i += 1
    return ents[:90]


def format_entities(text: str, kind: str) -> list:
    n = u16len(text)
    if kind == "bold":
        return [types.MessageEntityBold(0, n)]
    if kind == "spoiler":
        return [types.MessageEntitySpoiler(0, n)]
    if kind == "underline":
        return [types.MessageEntityUnderline(0, n)]
    if kind == "code":
        return [types.MessageEntityCode(0, n)]
    return []


# ---------------------------------------------------------------- پیام‌های خروجی (5,6,7,10,13)
_auto_ids: OrderedDict = OrderedDict()      # پیام‌هایی که خودِ برنامه فرستاده (دست نمی‌خورن)
GAME_WORDS = ("میو", "پیشی", "ماهی", "یخچال میویی", "بانک میویی", "کارخونه میویی", "ماینر میو", "ازدواج میو",
              "زندان میویی", "منو", "منو سلف", "menu", "help", "راهنما", "save", "ذخیره", "سیو", "group", "private")


def mark_auto(result):
    for m in result if isinstance(result, list) else [result]:
        if getattr(m, "id", None) is not None:
            _auto_ids[(getattr(m, "chat_id", None), m.id)] = 1
    while len(_auto_ids) > 3000:
        _auto_ids.popitem(last=False)


def install_send_marker():
    for name in ("send_message", "send_file"):
        orig = getattr(client, name)

        async def wrapper(*a, _orig=orig, **k):
            res = await _orig(*a, **k)
            mark_auto(res)
            return res
        setattr(client, name, wrapper)


def is_mozi_command(text: str) -> bool:
    t = norm(text)
    if not t:
        return False
    if t in GAME_WORDS or t.split()[0] in ("راهنما", "help", "rmg"):
        return True
    try:
        if M["persian_to_en"](t):
            return True
        if M["calc_extract"](t) is not None:
            return True
    except Exception:
        pass
    first = t.lower().split()[0]
    if first in ("meow", "clock", "afk", "farm", "log", "ttl", "feed", "rescue", "fish", "miner", "main", "bank", "factory",
                 "clean", "delete", "guide", "safe", "jail", "confirm", "ai", "tr", "translate", "pm", "say", "job",
                 "marry", "calc"):
        return True
    try:        # متن‌های دوره‌ای «کلمه» و وظیفه‌ها
        for v in M.get("say_cfg", {}).values():
            if t in [norm(w) for w in v.get("words", [])]:
                return True
        for v in M.get("jobs", {}).values():
            if t == norm(str(v.get("send", ""))):
                return True
    except Exception as e:
        log(f"cmd check: {e}")
    return False


def in_flow() -> bool:
    return bool(M.get("delete_flow_stage") or M.get("awaiting_farm_group") or M.get("feed_setup_stage"))


async def autodelete(msg, seconds: int):
    await asyncio.sleep(seconds)
    try:
        await msg.delete()
    except Exception as e:
        log(f"autodel: {e}")


async def transform_outgoing(event):
    msg = event.message
    if not (cfg["format"] != "off" or cfg["typing"] or cfg["autotr"] != "off" or cfg["premium"] or cfg["autodel"]):
        return
    text = msg.message or ""
    flow = in_flow()          # قبل از اینکه هندلر اصلی وضعیت رو عوض کنه
    if flow or (text and (is_mozi_command(text) or is_plus_command(event, text))):
        return
    await asyncio.sleep(0.7)               # فرصت ثبت پیام‌های خودکار برنامه
    if (event.chat_id, event.id) in _auto_ids:
        return
    if getattr(msg, "fwd_from", None) or getattr(msg, "via_bot_id", None) or text.startswith((M.get("PM_MARK", "\u2063"), "MZ1:")):
        return
    if event.is_private:
        chat = await event.get_chat()
        if getattr(chat, "bot", False):
            return
    if cfg["autodel"] and event.chat_id != M.get("OWNER_ID"):
        spawn(autodelete(msg, cfg["autodel"]))
    # متن‌های دارای لینک/فرمت دستی دست نمی‌خورن تا خراب نشن
    if not text or msg.entities or text.startswith("/"):
        return
    new = text
    if cfg["autotr"] != "off":
        try:
            new = (await asyncio.to_thread(M["_gtranslate_sync"], text, cfg["autotr"]))[0] or text
        except Exception as e:
            log(f"autotr: {e}")
    ents = format_entities(new, cfg["format"])
    if cfg["premium"] and _emoji_map and cfg["format"] != "code":
        ents += emoji_entities(new)
    if cfg["typing"] and 3 <= len(new) <= 600 and not msg.media:
        step = max(1, len(new) // 12)
        for i in range(step, len(new), step):
            try:
                await msg.edit(new[:i] + " ▌", parse_mode=None)
            except Exception as e:
                log(f"typing: {e}")
                break
            await asyncio.sleep(0.5)
    elif new == text and not ents:
        return
    try:
        await msg.edit(new, formatting_entities=ents)
    except Exception as e:
        log(f"transform: {e}")
        try:
            await msg.edit(new, parse_mode=None)
        except Exception:
            pass


class _Probe:
    """برای تشخیص دستور بدون اجرا"""
    def __init__(self, ev):
        self.is_reply = getattr(ev, "is_reply", False)
        self.is_private = getattr(ev, "is_private", False)
        self.chat_id = ev.chat_id


def is_plus_command(event, text: str) -> bool:
    raw = text.strip().lstrip(".")
    parts = raw.split(None, 1)
    if not parts:
        return False
    arg = parts[1].strip() if len(parts) > 1 else ""
    args = norm(arg).split()
    run = _match(_Probe(event), norm(parts[0]).replace(" ", ""), arg, args, args[0] if args else "", norm(arg))
    if run is None:
        return False
    run.close()
    return True


_outgoing_seen: OrderedDict = OrderedDict()


async def pre_handler(event) -> bool:
    """ابتدای handler اصلی. True = پیام تموم شد (دستور جدید، یا حالت نقطه نذاشت دستور حساب بشه)"""
    silent = isinstance(event, M.get("_SilentEvent", ()))
    raw = (event.raw_text or "").strip()
    if raw.startswith(M.get("PM_MARK", "\u2063")):
        return False
    if not silent and cfg["dot"] and not in_flow():
        if raw.startswith(".") and len(raw) > 1 and not raw.startswith(".."):
            body = raw[1:]
            if await command(event, body):
                return True
            _set_text(event, body)
            return False
        return True
    return await command(event, raw)


def _set_text(event, body: str):
    msg = getattr(event, "message", None)
    if msg is not None and msg is not event:
        msg.message = body
        if hasattr(msg, "_text"):
            msg._text = None
        msg.entities = None
    else:
        event.raw_text = event.text = body


# ---------------------------------------------------------------- پیام‌های ورودی
_sec_seen: OrderedDict = OrderedDict()
_react_seen: OrderedDict = OrderedDict()
_mention_seen: OrderedDict = OrderedDict()
_warn_seen: OrderedDict = OrderedDict()
_comment_done: OrderedDict = OrderedDict()
_member: dict = {}


def lock_hit(msg) -> bool:
    L = cfg["locks"]
    if L.get("all"):
        return True
    checks = {
        "forward": bool(msg.fwd_from), "photo": bool(msg.photo), "voice": bool(msg.voice),
        "round": bool(msg.video_note), "sticker": bool(msg.sticker), "gif": bool(msg.gif),
        "video": bool(msg.video and not msg.gif and not msg.video_note and not msg.sticker),
        "audio": bool(msg.audio),
        "file": bool(msg.document and not (msg.voice or msg.video or msg.audio or msg.sticker or msg.gif or msg.video_note)),
        "text": bool(msg.message and not msg.media),
        "link": bool(re.search(r"(https?://|t\.me/|www\.|@\w{4,})", msg.message or "", re.I))
                or any(isinstance(e, (types.MessageEntityUrl, types.MessageEntityTextUrl)) for e in (msg.entities or [])),
    }
    return any(L.get(k) and v for k, v in checks.items())


async def is_member(uid: int) -> bool:
    hit = _member.get(uid)
    if hit and time.time() - hit[1] < (600 if hit[0] else 20):
        return hit[0]
    try:
        p = await client.get_permissions(cfg["fjoin"], uid)
        ok = not (getattr(p, "has_left", False) or getattr(p, "is_banned", False))
    except Exception as e:
        if type(e).__name__ != "UserNotParticipantError":
            log(f"fjoin check: {e}")
            return True            # اگه بررسی ممکن نبود پیام کسی پاک نمیشه
        ok = False
    if len(_member) > 2000:
        _member.clear()
    _member[uid] = (ok, time.time())
    return ok


async def incoming(event):
    try:
        await _incoming(event)
    except Exception as e:
        log(f"plus incoming: {type(e).__name__}: {e}")


async def _incoming(event):
    msg = event.message
    cid, uid = event.chat_id, event.sender_id
    service = M.get("TELEGRAM_SERVICE_IDS", ())
    exempt = uid in M.get("ADMIN_IDS", []) or uid in M.get("OPS_IDS", []) or uid in service or uid == M.get("OWNER_ID")

    # کامنت اول: پست کانال که خودکار به گروه گفتگو فوروارد میشه
    if cfg["comments"] and event.is_group and msg.fwd_from and getattr(msg.fwd_from, "channel_post", None) \
            and getattr(msg.fwd_from, "saved_from_msg_id", None) and str(uid) in cfg["comments"]:
        key = (uid, msg.fwd_from.channel_post)
        if key not in _comment_done and time.time() - msg.date.timestamp() < 120:
            _comment_done[key] = 1
            while len(_comment_done) > 500:
                _comment_done.popitem(last=False)
            await asyncio.sleep(random.uniform(1.5, 3))
            await msg.reply(cfg["comments"][str(uid)], parse_mode=None)

    sender = None
    if event.is_private:
        sender = await event.get_sender()
        is_bot = bool(getattr(sender, "bot", False))
        if not exempt and not is_bot and uid not in cfg["allowed"]:
            body = norm(msg.message or "").casefold()
            if lock_hit(msg) or (cfg["filter_on"] and any(w in body for w in cfg["filters"])):
                await msg.delete()
                return
            if cfg["fjoin"] and not await is_member(uid):
                await msg.delete()
                if not throttled(_warn_seen, uid, 120):
                    await client.send_message(cid, f"برای پیام دادن اول عضو {cfg['fjoin']} شو، بعد دوباره پیام بده.", parse_mode=None)
                return
        if cfg["sec_on"] and not exempt and not is_bot and not M.get("afk_enabled") \
                and not throttled(_sec_seen, uid, cfg["sec_hours"] * 3600):
            await event.reply(cfg["sec_text"], parse_mode=None)

    if cfg["seen"] == "all" or (cfg["seen"] == "private" and event.is_private) or (cfg["seen"] == "group" and event.is_group):
        if uid not in service:
            await msg.mark_read()

    emo = cfg["react"].get(str(cid))
    if emo and not msg.action and not throttled(_react_seen, cid, 4):
        await client(functions.messages.SendReactionRequest(
            peer=await event.get_input_chat(), msg_id=msg.id, reaction=[types.ReactionEmoji(emoticon=emo)]))

    if cfg["mention"] and event.is_group and msg.mentioned and not throttled(_mention_seen, (cid, uid), 20):
        chat = await event.get_chat()
        s = await event.get_sender()
        uname = getattr(chat, "username", None)
        real = str(cid)
        link = f"https://t.me/{uname}/{msg.id}" if uname else (f"https://t.me/c/{real[4:]}/{msg.id}" if real.startswith("-100") else "—")
        await client.send_message("me", f"🔔 تگ شدی\n👥 {getattr(chat, 'title', cid)}\n👤 {getattr(s, 'first_name', None) or uid}\n"
                                        f"💬 {(msg.message or '')[:300]}\n🔗 {link}", parse_mode=None)


async def memory_loop():
    """پاک‌سازی دوره‌ای حافظه (50)"""
    while True:
        await asyncio.sleep(900)
        for k in list(_member):
            if time.time() - _member[k][1] > 600:
                _member.pop(k, None)
        peers = M.get("pm_peers")
        if peers is not None and len(peers) > 500:
            peers.clear()
        gc.collect()
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def menu_state() -> dict:
    return {"px_typing": bool(cfg["typing"]), "px_dot": bool(cfg["dot"]), "px_premium": bool(cfg["premium"]),
            "px_format": cfg["format"], "px_autotr": cfg["autotr"]}


def setup(g: dict):
    """قبل از تعریف هندلر اصلی صدا زده میشه تا هندلر خروجی زودتر ثبت بشه"""
    global M, client, CFG_FILE
    M = g
    client = g["client"]
    CFG_FILE = os.path.join(os.path.dirname(os.path.abspath(g["session_name"])), "plus_settings.json")
    load()
    install_send_marker()

    async def out_handler(event):
        try:
            await transform_outgoing(event)
        except Exception as e:
            log(f"plus outgoing: {e}")

    client.add_event_handler(out_handler, events.NewMessage(outgoing=True))
    client.add_event_handler(incoming, events.NewMessage(incoming=True))


async def start():
    """بعد از لاگین"""
    if cfg["emoji_pack"]:
        try:
            await load_pack(cfg["emoji_pack"])
        except Exception as e:
            log(f"emoji pack: {e}")
    for cid, name in list(cfg["actions"].items()):
        set_action(int(cid), name)
    spawn(memory_loop())
