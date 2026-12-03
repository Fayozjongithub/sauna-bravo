"""Bravo Sauna bron boti sozlamalari.

Narxlar, ish vaqtlari, telefon, manzil, Instagram va admin kalitini shu yerda o'zgartirasiz.
"""
import os
from pathlib import Path

# Maxfiy qiymatlar kodda emas: kompyuterda .env faylida, serverda — muhit o'zgaruvchilarida.
_env = Path(__file__).with_name(".env")
if _env.exists():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import re as _re


def _clean(name: str, pattern: str | None = None) -> str:
    """Nusxalashda tushib qolgan bo'sh joy, qo'shtirnoq, 'KEY=' kabi qo'shimchalarni olib tashlaydi."""
    v = os.getenv(name, "").strip().strip("'\"").strip()
    if v.upper().startswith(name + "="):
        v = v.split("=", 1)[1].strip().strip("'\"")
    if pattern:
        m = _re.search(pattern, v)
        v = m.group(0) if m else v
    os.environ[name] = v
    return v


# @BotFather dan olingan token
BOT_TOKEN = _clean("BOT_TOKEN", r"\d{6,}:[A-Za-z0-9_-]{30,}")

# MAXFIY ADMIN KALITI — asosiy admin bir marta kirishi uchun (/admin KALIT).
ADMIN_KEY = _clean("ADMIN_KEY")

# Ma'lumotlar bazasi: bo'sh bo'lsa — SQLite fayl; serverda Neon/Postgres manzili (postgresql://...)
# Neon "psql 'postgresql://...'" ko'rinishida bersa ham, ichidagi manzil olinadi.
DATABASE_URL = _clean("DATABASE_URL", r"postgres(?:ql)?://[^\s'\"]+")

if not BOT_TOKEN or not ADMIN_KEY:
    raise SystemExit("BOT_TOKEN va ADMIN_KEY o'rnatilmagan (.env yoki server sozlamalari)")

# Ixtiyoriy: bronlar xodimlar guruhiga ham kelsin desangiz, guruh ID sini yozing
# (botni guruhga qo'shib, guruhda /id yozing). 0 = guruh ishlatilmaydi.
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))
ADMIN_IDS: list[int] = []  # qo'shimcha doimiy adminlar (ixtiyoriy)
# Asosiy admin: kalit bilan BIRINCHI kirgan odam avtomatik asosiy admin bo'ladi.
# Shundan keyin kalit bilan boshqa hech kim kira olmaydi — yangi adminlarni faqat asosiy admin
# bir martalik taklif havolasi orqali qo'shadi. Zaxira uchun Telegram ID ni shu yerga ham yozish mumkin.
OWNER_IDS: list[int] = []
INVITE_HOURS = 24  # taklif havolasi necha soat amal qiladi

SAUNA_NAME = "Bravo Sauna"
PHONE = "+998 XX XXX XX XX"
ADDRESS = "Manzilni shu yerga yozing"
# Xaritadagi joy, masalan: LOCATION = (41.311081, 69.240562).  None = xarita ko'rsatilmaydi.
LOCATION = None
INSTAGRAM_URL = "https://www.instagram.com/bravo_hotel.uz/"
INSTAGRAM_DISCOUNT = 10  # foiz

GENDERS = {"erkak": "Erkaklar", "ayol": "Ayollar"}

# Xonalar.
#   pricing: per_person — narx har bir kishi uchun; flat — butun zal uchun. (price_2h = 2 soat narxi, 1 soat = yarmi)
#   schedule: kim uchun qaysi vaqt.  "all" = erkak/ayol farqi yo'q.
#             "02:00" kabi tugash vaqti boshlanishdan kichik bo'lsa — ertasi kuni degani.
ROOMS = {
    "klassik": {
        "name": "Sauna + basseyn",
        "emoji": "♨️",
        "pricing": "per_person",
        "price_2h": 250_000,
        "capacity": 10,
        "desc": "Issiq sauna va salqin basseyn — ikkalasi ham narxga kiradi",
        "schedule": {"erkak": ("17:30", "23:00"), "ayol": ("08:00", "16:00")},
    },
    "premium": {
        "name": "Premium sauna + basseyn",
        "emoji": "👑",
        "pricing": "flat",
        "price_2h": 1_500_000,
        "capacity": 15,
        "desc": "Sauna va basseyn butunlay faqat siz va yaqinlaringiz uchun",
        "schedule": {"all": ("08:00", "02:00")},
    },
}

DURATIONS = [1, 2]   # tanlanadigan soatlar
SLOT_STEP_MIN = 30   # boshlanish vaqtlari qadami (daqiqa): 17:30, 18:00, 18:30 ...
DAYS_AHEAD = 7

# Mini App (bron sahifasi). Doimiy https manzilingiz bo'lsa shu yerga yozing,
# bo'sh qolsa tools/cloudflared.exe orqali avtomatik vaqtinchalik manzil ochiladi.
WEBAPP_URL = os.getenv("WEBAPP_URL", "")
WEB_PORT = int(os.getenv("PORT", "8080"))
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
DATA_DIR = os.getenv("DATA_DIR", "")  # bo'sh = bot papkasi; serverda doimiy disk (masalan /data)
# /start dagi surat (namuna). O'z suratingizni assets/welcome_photo.jpg qilib qo'ysangiz, o'sha chiqadi.
WELCOME_PHOTO_URL = "https://images.unsplash.com/photo-1770573319864-b3513c899089?auto=format&fit=crop&w=1280&h=720&q=75"
REMIND_BEFORE_HOURS = 2  # tasdiqlangan mijozga necha soat oldin eslatma
TIMEZONE = "Asia/Tashkent"
