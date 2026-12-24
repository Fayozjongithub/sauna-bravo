"""Bravo Sauna — Telegram bron boti (aiogram 3) + Mini App serveri.

Mijoz bron sahifasida (Mini App): til → erkak/ayol → joy → kun → davomiylik → bo'sh vaqt → mehmonlar
→ Instagram chegirma → ism, telefon → tekshirish → tasdiq.
Oddiy saunada erkaklar va ayollar vaqti alohida, premiumda farqi yo'q (config.py → ROOMS[...]["schedule"]).
Bir vaqtga faqat bitta bron: db.add_if_free() tekshirish va yozishni bitta qulflangan tranzaksiyada qiladi.
Mijozga xabarlar 3 tilda (i18n.py), adminlarga o'zbekcha.
"""
import asyncio
import csv
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import KICKED, MEMBER, ChatMemberUpdatedFilter
from aiogram.types import ChatMemberUpdated
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    KeyboardButton,
    MenuButtonWebApp,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiohttp import web

import config as cfg
import db
from i18n import DEFAULT, GENDERS, LANG_BUTTONS, LANGS, MONTHS, WEEKDAYS, all_texts, norm, t

TZ = ZoneInfo(cfg.TIMEZONE)
ASSETS = Path(__file__).with_name("assets")
PHOTOS = ASSETS / "rooms"   # assets/rooms/klassik/*.jpg, assets/rooms/premium/*.jpg
WEB_DIR = Path(__file__).with_name("webapp")
router = Router()
LINE = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"
WEBAPP_URL = ""     # ishga tushganda aniqlanadi
BOT_USERNAME = ""   # ishga tushganda aniqlanadi
HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


class Feedback(StatesGroup):
    text = State()


# ═════════════ yordamchilar ═════════════

def now() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None)


def today0() -> datetime:
    return now().replace(hour=0, minute=0, second=0, microsecond=0)


def user_lang(uid: int, tg_code: str | None = None) -> str:
    return db.get_lang(uid) or norm(tg_code)


def is_owner(uid: int) -> bool:
    return uid in cfg.OWNER_IDS or uid in db.owner_ids()


def is_admin(uid: int) -> bool:
    return is_owner(uid) or uid in cfg.ADMIN_IDS or uid in db.admin_ids()


def new_invite_link(owner_id: int) -> str:
    token = secrets.token_urlsafe(12)
    db.create_invite(token, owner_id, now())
    return f"https://t.me/{BOT_USERNAME}?start=adm_{token}"


def try_owner_login(user_id: int, name: str, key: str) -> tuple[bool, str]:
    """Maxfiy kalit bilan kirish. Faqat asosiy admin hali yo'q bo'lsa ishlaydi."""
    if not hmac.compare_digest(key.strip(), cfg.ADMIN_KEY):
        return False, "Kalit noto'g'ri"
    if is_owner(user_id):
        return True, "Siz allaqachon asosiy adminsiz"
    if db.claim_owner(user_id, name):
        return True, "Siz asosiy adminsiz. Yangi adminlarni faqat siz qo'shasiz"
    return False, "Asosiy admin allaqachon bor. Yangi adminni u taklif havolasi orqali qo'shadi"


def money(x: int, lang: str = "uz") -> str:
    cur = {"uz": "so'm", "ru": "сум", "en": "UZS"}[lang]
    return f"{int(x):,}".replace(",", " ") + " " + cur


def nice_date(d: datetime, lang: str = "uz") -> str:
    if lang == "en":
        return f"{WEEKDAYS['en'][d.weekday()]}, {d.day} {MONTHS['en'][d.month - 1]}"
    sep = "-" if lang == "uz" else " "
    return f"{d.day}{sep}{MONTHS[lang][d.month - 1]}, {WEEKDAYS[lang][d.weekday()]}"


def rname(key: str, lang: str = "uz") -> str:
    n = cfg.ROOMS.get(key, {}).get("name", key)
    return n.get(lang, n["uz"]) if isinstance(n, dict) else n


def rdesc(key: str, lang: str = "uz") -> str:
    d = cfg.ROOMS[key]["desc"]
    return d.get(lang, d["uz"]) if isinstance(d, dict) else d


def hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def fmt_min(m: int) -> str:
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def window(room: str, gender: str | None) -> tuple[int, int] | None:
    """Shu xona va jins uchun ish oralig'i (kun boshidan daqiqalarda). Tugash < boshlanish → ertasi kun."""
    sched = cfg.ROOMS[room]["schedule"]
    key = "all" if "all" in sched else gender
    if key not in sched:
        return None
    ws, we = hm(sched[key][0]), hm(sched[key][1])
    if we <= ws:
        we += 24 * 60
    return ws, we


def is_mixed(room: str) -> bool:
    return "all" in cfg.ROOMS[room]["schedule"]


def schedule_text(room: str, lang: str = "uz") -> str:
    sched = cfg.ROOMS[room]["schedule"]
    if "all" in sched:
        a, b = sched["all"]
        return f"{t(lang, 'sched_mixed')} · {a} – {b}"
    return " · ".join(f"{t(lang, 'sched_gender', g=GENDERS[lang][g])} {a} – {b}" for g, (a, b) in sched.items())


def day_grid(room: str, gender: str | None, day: datetime, gap: int = cfg.CLEANUP_MIN, skip: int = 0) -> list[tuple[int, list[int]]]:
    """Kunning hali o'tmagan har bir boshlanish vaqti: [(daqiqa, [mumkin bo'lgan soatlar]), ...]. Bo'sh ro'yxat = BAND.

    gap — bronlar orasidagi tanaffus (admin uchun 0), skip — ko'chirilayotgan bronning o'zi (hisobga olinmaydi).
    """
    w = window(room, gender)
    if not w:
        return []
    ws, we = w
    busy = db.intervals(room, day + timedelta(minutes=ws), day + timedelta(minutes=we), gap, skip)
    t_now = now()
    out = []
    for s in range(ws, we - min(cfg.DURATIONS) * 60 + 1, cfg.SLOT_STEP_MIN):
        start = day + timedelta(minutes=s)
        if start <= t_now:
            continue
        durs = []
        for d in cfg.DURATIONS:
            end = start + timedelta(hours=d)
            if s + d * 60 <= we and all(not (start < be and bs < end) for bs, be in busy):
                durs.append(d)
        out.append((s, durs))
    return out


def day_slots(*args, **kw) -> list[tuple[int, list[int]]]:
    """Faqat bo'sh boshlanish vaqtlari."""
    return [(s, durs) for s, durs in day_grid(*args, **kw) if durs]


def extra_people(room_key: str, people: int) -> int:
    r = cfg.ROOMS[room_key]
    return max(0, people - r["included_people"]) if r["pricing"] == "flat" and r.get("included_people") else 0


def price_for(room_key: str, hours: int, people: int, discount: int = 0) -> tuple[int, int]:
    """(chegirmasiz narx, yakuniy narx).
    per_person: 2 soat narxi × kishi (1 soat — yarmi).
    flat: butun zal; included_people kishidan oshgan har biri uchun +extra_person so'm.
    """
    r = cfg.ROOMS[room_key]
    base = r["price_2h"] * hours // 2
    if r["pricing"] == "per_person":
        base *= people
    else:
        base += extra_people(room_key, people) * r.get("extra_person", 0)
    return base, base * (100 - discount) // 100


def price_line(key: str, lang: str = "uz") -> str:
    r = cfg.ROOMS[key]
    who = t(lang, "per_person") if r["pricing"] == "per_person" else t(lang, "whole_hall")
    s = (f"{t(lang, 'hours_n', n=2)} — <b>{money(r['price_2h'], lang)}</b> · "
         f"{t(lang, 'hours_n', n=1)} — <b>{money(r['price_2h'] // 2, lang)}</b> ({who})")
    if r["pricing"] == "flat" and r.get("included_people"):
        s += "\n" + t(lang, "extra_note", n=r["included_people"], price=money(r["extra_person"], lang))
    return s


def breakdown(room_key: str, hours: int, people: int, discount: int, lang: str = "uz") -> str:
    r = cfg.ROOMS[room_key]
    unit = r["price_2h"] * hours // 2
    base, final = price_for(room_key, hours, people, discount)
    if r["pricing"] == "per_person":
        s = f"{money(unit, lang)} × {t(lang, 'people_n', n=people)} = {money(base, lang)}"
    else:
        s = f"{t(lang, 'hours_n', n=hours)}, {t(lang, 'whole_hall')} = {money(unit, lang)}"
        ex = extra_people(room_key, people)
        if ex:
            s += f"\n+ {t(lang, 'people_n', n=ex)} × {money(r['extra_person'], lang)} = {money(ex * r['extra_person'], lang)}"
    if discount:
        s += f"\nInstagram −{discount}%: −{money(base - final, lang)}"
    return s + f"\n<b>{t(lang, 'l_total')}: {money(final, lang)}</b>"


def app_url(lang: str, admin: bool = False) -> str:
    return f"{WEBAPP_URL}/?lang={lang}" + ("#admin" if admin else "")


def main_menu(lang: str) -> ReplyKeyboardMarkup:
    book = (KeyboardButton(text=t(lang, "btn_book"), web_app=WebAppInfo(url=app_url(lang))) if WEBAPP_URL
            else KeyboardButton(text=t(lang, "btn_book")))
    return ReplyKeyboardMarkup(
        keyboard=[[book], [KeyboardButton(text=t(lang, "btn_call"))], [KeyboardButton(text=t(lang, "btn_prices")), KeyboardButton(text=t(lang, "btn_my"))],
                  [KeyboardButton(text=t(lang, "btn_contact")), KeyboardButton(text=t(lang, "btn_lang"))]],
        resize_keyboard=True, input_field_placeholder=t(lang, "placeholder"))


def call_row(lang: str) -> list:
    """Raqam terish tugmasi. Telegram tugmada tel: havolani qabul qilmaydi — /call sahifasi terish oynasini ochadi."""
    return [(t(lang, "call_now"), f"{WEBAPP_URL}/call?lang={lang}")] if WEBAPP_URL.startswith("https") else []


def ikb(rows, lang: str = "uz") -> InlineKeyboardMarkup:
    out = []
    for row in rows:
        btns = []
        for text, d in row:
            if d.startswith("http"):
                btns.append(InlineKeyboardButton(text=text, url=d))
            elif d == "go_book" and WEBAPP_URL:
                btns.append(InlineKeyboardButton(text=text, web_app=WebAppInfo(url=app_url(lang))))
            elif d == "go_admin" and WEBAPP_URL:
                btns.append(InlineKeyboardButton(text=text, web_app=WebAppInfo(url=app_url("uz", admin=True))))
            elif d in ("go_admin", "go_book"):
                continue
            else:
                btns.append(InlineKeyboardButton(text=text, callback_data=d))
        if btns:
            out.append(btns)
    return InlineKeyboardMarkup(inline_keyboard=out)


def hours_of(b) -> int:
    return round((datetime.fromisoformat(b["end"]) - datetime.fromisoformat(b["start"])).total_seconds() / 3600)


def card(b, lang: str = "uz", for_admin: bool = False) -> str:
    """Bron kartochkasi. for_admin=True — o'zbekcha, mijoz ma'lumotlari va Instagram holati bilan."""
    if for_admin:
        lang = "uz"
    start, end = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
    lines = [f"<b>{rname(b['room'], lang)}</b>", LINE,
             f"{t(lang, 'l_date')}: {nice_date(start, lang)}",
             f"{t(lang, 'l_time')}: {start:%H:%M} – {end:%H:%M} ({t(lang, 'hours_n', n=hours_of(b))})",
             f"{t(lang, 'l_guests')}: {t(lang, 'people_n', n=b['people'])}"]
    if b["gender"] and b["room"] in cfg.ROOMS and not is_mixed(b["room"]):
        lines.append(f"{t(lang, 'l_session')}: {GENDERS[lang].get(b['gender'], b['gender'])}")
    if b["discount"]:
        pend = f" ({t(lang, 'insta_pending')})" if b["insta_status"] == "claimed" else ""
        lines.append(f"{t(lang, 'l_insta')}: −{b['discount']}%{pend}")
    lines.append(f"{t(lang, 'l_price')}: <b>{money(b['price'], lang)}</b>")
    if for_admin and b["source"] == "block":
        return (f"⛔ <b>Yopiq vaqt</b> — {rname(b['room'])}\n{nice_date(start)}, {start:%H:%M} – {end:%H:%M}\n"
                f"Sabab: {escape(b['name'])}")
    if for_admin and b["source"] == "admin":
        lines.append("📞 Admin qo'shgan (telefon/joyida)")
    if for_admin:
        user = f" · @{b['username']}" if b["username"] else ""
        lines += [LINE, f"Mijoz: {escape(b['name'])}{user}", f"Telefon: <code>{escape(b['phone'])}</code>",
                  f"Til: {b['lang'] or '—'}"]
        if b["instagram"]:
            st = {"claimed": "⏳ obunani tekshiring", "verified": "✅ obuna tasdiqlangan",
                  "rejected": "❌ obuna yo'q — chegirma olib tashlangan"}.get(b["insta_status"], "")
            lines.append(f"Instagram: {escape(b['instagram'])} — {st}")
    return "\n".join(lines)


def status_text(status: str, lang: str) -> str:
    return t(lang, f"st_{status}") if status in ("pending", "confirmed", "rejected", "cancelled") else status


def room_photos(key: str) -> list[Path]:
    folder = PHOTOS / key
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))[:10]


def map_buttons(lang: str = "uz") -> list:
    if not cfg.LOCATION:
        return []
    lat, lon = cfg.LOCATION
    return [[(t(lang, "map"), getattr(cfg, "MAP_URL", "") or f"https://yandex.uz/maps/?pt={lon},{lat}&z=17&l=map")],
            [(t(lang, "taxi"), f"https://3.redirect.appmetrica.yandex.com/route?end-lat={lat}&end-lon={lon}"
                               "&appmetrica_tracking_id=1178268795219780156")]]


def admin_markup(b) -> InlineKeyboardMarkup:
    rows = []
    if b["status"] == "pending":
        rows.append([("✅ Tasdiqlash", f"adm:ok:{b['id']}"), ("❌ Rad etish", f"adm:no:{b['id']}")])
    if b["instagram"] and b["insta_status"] == "claimed":
        handle = b["instagram"].lstrip("@")
        rows.append([("📸 Profilini ochish", f"https://www.instagram.com/{handle}/")])
        rows.append([("📸 Obuna bor", f"ig:ok:{b['id']}"), ("📸 Obuna yo'q", f"ig:no:{b['id']}")])
    elif b["instagram"] and b["insta_status"] == "verified" and b["status"] in db.ACTIVE:
        rows.append([("📸 Obunadan chiqib ketgan", f"ig:no:{b['id']}")])
    rows.append([("Barcha bronlar", "go_admin")])
    return ikb(rows)


# ═════════════ bron yaratish, admin qarori, Instagram tekshiruvi ═════════════

async def create_booking(bot: Bot, *, user_id, username, name, phone, room, gender, start: datetime,
                         hours: int, people: int, instagram: str | None, insta_status: str | None, lang: str):
    """Bron yaratadi (vaqt band bo'lsa None) va adminlarga xabar yuboradi."""
    disc = cfg.INSTAGRAM_DISCOUNT if instagram and insta_status in ("claimed", "verified") else 0
    _, final = price_for(room, hours, people, disc)
    end = start + timedelta(hours=hours)
    bid = db.add_if_free(
        gap=cfg.CLEANUP_MIN, user_id=user_id, username=username, name=name, phone=phone, room=room, gender=gender,
        start=start.isoformat(timespec="minutes"), end=end.isoformat(timespec="minutes"), people=people,
        price=final, created=now().isoformat(timespec="minutes"), instagram=instagram, discount=disc,
        insta_status=insta_status if instagram else None, lang=lang,
    )
    if not bid:
        return None
    b = db.get(bid)
    await notify_admins(bot, f"🔔 <b>YANGI BRON №{bid}</b>\n\n{card(b, for_admin=True)}\n{LINE}\n"
                             f"{breakdown(room, hours, people, disc)}", admin_markup(b))
    return b


async def tell_user(bot: Bot, b, text: str, markup=None):
    if not b["user_id"]:
        return  # admin qo'shgan bron / yopiq vaqt — Telegram foydalanuvchisi yo'q
    try:
        await bot.send_message(b["user_id"], text, reply_markup=markup)
    except TelegramForbiddenError:
        db.mark_blocked(b["user_id"])  # mijoz botni o'chirib qo'ygan
    except Exception:
        logging.exception("Mijozga xabar yuborib bo'lmadi")


# ═════════════ obunachilarni hisoblash ═════════════

class TrackUsers(BaseMiddleware):
    """Botga yozgan har bir odamni bazaga yozadi — Telegram obunachilar sonini o'zi bermaydi."""
    async def __call__(self, handler, event, data):
        u = data.get("event_from_user")
        if u and not u.is_bot:
            try:
                db.touch_user(u.id, u.full_name, u.username, now())
            except Exception:
                logging.exception("touch_user")
        return await handler(event, data)


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=KICKED))
async def user_blocked_bot(e: ChatMemberUpdated):
    db.mark_blocked(e.from_user.id)


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=MEMBER))
async def user_unblocked_bot(e: ChatMemberUpdated):
    pass  # TrackUsers allaqachon blocked=0 qilib qo'ydi


def stats_text() -> str:
    s = db.stats(now())
    avg, cnt = s["rating"]
    langs = ", ".join(f"{k}: {v}" for k, v in sorted(s["lang"].items(), key=lambda x: -x[1]))
    return (f"📊 <b>Statistika</b>\n{LINE}\n"
            f"👥 Botga kirganlar jami: <b>{s['users']}</b>\n"
            f"   • faol: {s['active']} · botni o'chirganlar: {s['blocked']}\n"
            f"   • yangi: bugun {s['new_today']} · 7 kun {s['new_week']} · shu oy {s['new_month']}\n"
            f"   • so'nggi 7 kunda kirgan: {s['seen_week']}\n"
            f"   • til: {langs or '—'}\n{LINE}\n"
            f"🧖 Bron qilgan mijozlar: <b>{s['clients']}</b>\n"
            f"📅 Shu oydagi bronlar: {s['bk_month']} · kutilmoqda: {s['bk_pending']}\n"
            f"💰 Shu oy tasdiqlangan daromad: <b>{money(s['rev_month'])}</b>\n"
            f"⭐ O'rtacha baho: {f'{avg:.1f} ({cnt} ta)' if cnt else '—'}")


async def apply_decision(bot: Bot, bid: int, status: str, who: str):
    """Admin qarori. Allaqachon ko'rib chiqilgan bo'lsa None qaytaradi."""
    b = db.get(bid)
    if not b or not db.decide(bid, status):
        return None
    if status == "confirmed" and datetime.fromisoformat(b["start"]) - now() <= timedelta(hours=cfg.REMIND_BEFORE_HOURS):
        db.set_field(bid, "reminded", 1)  # tasdiq xabarining o'zi eslatma bo'ladi
    b = db.get(bid)
    lang = b["lang"] or DEFAULT
    msg = t(lang, "confirmed_msg") if status == "confirmed" else t(lang, "rejected_msg", phone=cfg.PHONE)
    await tell_user(bot, b, msg + "\n\n" + card(b, lang))
    logging.info("Bron №%s → %s (%s)", bid, status, who)
    return b


async def apply_insta(bot: Bot, bid: int, ok: bool):
    """Admin Instagram obunasini tekshirdi. ok=False — chegirma olib tashlanadi, narx qayta hisoblanadi."""
    b = db.get(bid)
    # 'claimed' — birinchi tekshiruv; 'verified' + ok=False — mijoz keyin obunadan chiqib ketgan
    if not b or not b["instagram"] or b["insta_status"] not in ("claimed", "verified") \
            or (b["insta_status"] == "verified" and ok):
        return None
    handle = b["instagram"].lstrip("@").lower()
    lang = b["lang"] or DEFAULT
    if ok:
        db.set_handle_status(handle, "verified", checked=now())
        db.set_insta_result(bid, "verified")
        await tell_user(bot, b, t(lang, "insta_ok", d=b["discount"]))
    else:
        db.set_handle_status(handle, "rejected", checked=now())
        base, _ = price_for(b["room"], hours_of(b), b["people"], 0)
        db.set_insta_result(bid, "rejected", price=base, discount=0)
        await tell_user(bot, b, t(lang, "insta_no", price=money(base, lang)))
    return db.get(bid)


async def notify_admins(bot: Bot, text: str, markup=None):
    targets = set(cfg.ADMIN_IDS) | set(db.admin_ids())
    if cfg.ADMIN_CHAT_ID:
        targets.add(cfg.ADMIN_CHAT_ID)
    if not targets:
        logging.warning("Hech qanday admin yo'q — bron xabari yuborilmadi. Botga /admin KALIT yozing.")
    for chat in targets:
        try:
            await bot.send_message(chat, text, reply_markup=markup)
        except Exception:
            logging.exception("Admin %s ga yuborib bo'lmadi", chat)


# ═════════════ mijoz: menyu va til ═════════════

def lang_keyboard() -> InlineKeyboardMarkup:
    return ikb([[(LANG_BUTTONS[l], f"lang:{l}")] for l in LANGS])


async def send_welcome(m: Message, lang: str):
    own = ASSETS / "welcome_photo.jpg"
    photo = FSInputFile(own) if own.exists() else cfg.WELCOME_PHOTO_URL
    try:
        await m.answer_photo(photo, caption=t(lang, "welcome"), reply_markup=main_menu(lang))
    except Exception:
        await m.answer(t(lang, "welcome"), reply_markup=main_menu(lang))


@router.message(CommandStart(deep_link=True, magic=F.args.startswith("adm_")))
async def start_invite(m: Message, command: CommandObject, bot: Bot):
    """Asosiy admin yuborgan bir martalik taklif havolasi orqali admin bo'lish."""
    if is_admin(m.from_user.id):
        await m.answer("Siz allaqachon adminsiz.", reply_markup=ikb([[("Bronlarni ochish", "go_admin")]]))
        return
    owner = db.use_invite(command.args[4:], m.from_user.id, now() - timedelta(hours=cfg.INVITE_HOURS))
    if not owner or not is_owner(owner):
        await m.answer("Bu taklif havolasi eskirgan yoki allaqachon ishlatilgan. Asosiy admindan yangisini so'rang.")
        return
    db.add_admin(m.from_user.id, m.from_user.full_name)
    await m.answer("✅ Siz admin bo'ldingiz. Barcha yangi bronlar shu yerga keladi.",
                   reply_markup=ikb([[("Bronlarni ochish", "go_admin")]]))
    user = f" (@{m.from_user.username})" if m.from_user.username else ""
    try:
        await bot.send_message(owner, f"👤 <b>Yangi admin qo'shildi:</b> {escape(m.from_user.full_name)}{user}",
                               reply_markup=ikb([[("Adminlarni boshqarish", "adm_list")]]))
    except Exception:
        logging.exception("Asosiy adminga xabar yuborilmadi")


@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    lang = db.get_lang(m.from_user.id)
    if not lang:
        await m.answer("Tilni tanlang · Выберите язык · Choose language", reply_markup=lang_keyboard())
        return
    await send_welcome(m, lang)


@router.message(Command("til", "lang", "language", "язык"))
@router.message(F.text.in_(all_texts("btn_lang")))
async def change_lang(m: Message):
    await m.answer("Tilni tanlang · Выберите язык · Choose language", reply_markup=lang_keyboard())


@router.callback_query(F.data.startswith("lang:"))
async def pick_lang(c: CallbackQuery):
    lang = norm(c.data.split(":")[1])
    db.set_lang(c.from_user.id, lang)
    await c.message.edit_text(LANG_BUTTONS[lang] + " ✓")
    await send_welcome(c.message, lang)
    await c.answer()


@router.message(Command("id"))
async def show_id(m: Message):
    await m.answer(f"Chat ID: <code>{m.chat.id}</code>\nID: <code>{m.from_user.id}</code>")


@router.message(F.text.in_(all_texts("btn_prices")))
async def prices(m: Message):
    lang = user_lang(m.from_user.id, m.from_user.language_code)
    parts = [f"<b>{t(lang, 'prices_title')}</b>\n"]
    for k in cfg.ROOMS:
        parts.append(f"<b>{rname(k, lang)}</b>\n<i>{rdesc(k, lang)}</i>\n{price_line(k, lang)}\n{schedule_text(k, lang)}\n")
    parts.append(f"<b>{t(lang, 'included')}</b>\n" + "\n".join(f"{x['icon']} {x.get(lang, x['uz'])}" for x in cfg.INCLUDED) + "\n")
    parts.append(t(lang, "insta_offer", d=cfg.INSTAGRAM_DISCOUNT))
    await m.answer("\n".join(parts), reply_markup=ikb([[(t(lang, "btn_book"), "go_book")], call_row(lang),
                                                        [("Instagram", cfg.INSTAGRAM_URL)]], lang))


@router.message(F.text.in_(all_texts("btn_call")))
async def call_us(m: Message):
    lang = user_lang(m.from_user.id, m.from_user.language_code)
    await m.answer(t(lang, "call_text", phone=cfg.PHONE), reply_markup=ikb([call_row(lang)], lang))


@router.message(F.text.in_(all_texts("btn_contact")))
async def contact(m: Message):
    lang = user_lang(m.from_user.id, m.from_user.language_code)
    if cfg.LOCATION:
        await m.answer_venue(latitude=cfg.LOCATION[0], longitude=cfg.LOCATION[1],
                             title=cfg.SAUNA_NAME, address=cfg.ADDRESS)
    hours = "\n".join(f"{rname(k, lang)}: {schedule_text(k, lang)}" for k in cfg.ROOMS)
    await m.answer(f"<b>{cfg.SAUNA_NAME}</b>\n{LINE}\n{cfg.ADDRESS}\n{cfg.PHONE}\n\n{hours}",
                   reply_markup=ikb([call_row(lang)] + map_buttons(lang) + [[("Instagram", cfg.INSTAGRAM_URL)]], lang))


@router.message(F.text.in_(all_texts("btn_my")))
async def my_bookings(m: Message):
    lang = user_lang(m.from_user.id, m.from_user.language_code)
    rows = db.user_bookings(m.from_user.id, now())
    if not rows:
        await m.answer(t(lang, "no_bookings"), reply_markup=ikb([[(t(lang, "btn_book"), "go_book")]], lang))
        return
    for b in rows:
        await m.answer(f"{card(b, lang)}\n{LINE}\n{status_text(b['status'], lang)}",
                       reply_markup=ikb([[(t(lang, "move_btn"), f"mv:{b['id']}")],
                                         [(t(lang, "cancel_booking"), f"ucancel:{b['id']}")]]))
    await m.answer(f"<i>{t(lang, 'rules', h=cfg.CHANGE_BEFORE_HOURS)}</i>")


def can_change(b) -> bool:
    """Mijoz bronni boshlanishiga CHANGE_BEFORE_HOURS soatdan ko'p qolgandagina o'zgartira oladi."""
    return datetime.fromisoformat(b["start"]) - now() >= timedelta(hours=cfg.CHANGE_BEFORE_HOURS)


def own_active(c: CallbackQuery, bid: int):
    b = db.get(bid)
    return b if b and b["user_id"] == c.from_user.id and b["status"] in db.ACTIVE else None


@router.callback_query(F.data.startswith("mv:"))
async def move_start(c: CallbackQuery):
    lang = user_lang(c.from_user.id, c.from_user.language_code)
    b = own_active(c, int(c.data.split(":")[1]))
    if not b:
        await c.answer(t(lang, "cannot_cancel"), show_alert=True)
        return
    if not can_change(b):
        await c.answer(t(lang, "too_late", h=cfg.CHANGE_BEFORE_HOURS, phone=cfg.PHONE), show_alert=True)
        return
    days = []
    for i in range(cfg.DAYS_AHEAD):
        d = today0() + timedelta(days=i)
        label = t(lang, "today") if i == 0 else t(lang, "tomorrow") if i == 1 else f"{d.day} {MONTHS[lang][d.month - 1][:3]}"
        days.append((label, f"mvd:{b['id']}:{d:%Y%m%d}"))
    rows = [days[i:i + 3] for i in range(0, len(days), 3)]
    await c.message.answer(t(lang, "move_day", id=b["id"]), reply_markup=ikb(rows))
    await c.answer()


@router.callback_query(F.data.startswith("mvd:"))
async def move_day(c: CallbackQuery):
    lang = user_lang(c.from_user.id, c.from_user.language_code)
    _, bid, ds = c.data.split(":")
    b = own_active(c, int(bid))
    if not b:
        await c.answer(t(lang, "cannot_cancel"), show_alert=True)
        return
    day, h = datetime.strptime(ds, "%Y%m%d"), hours_of(b)
    slots = [s for s, durs in day_slots(b["room"], b["gender"], day, skip=b["id"]) if h in durs]
    if not slots:
        await c.answer(t(lang, "move_none"), show_alert=True)
        return
    btns = [(f"{fmt_min(s)}–{fmt_min(s + h * 60)}", f"mvt:{b['id']}:{ds}:{s}") for s in slots]
    await c.message.edit_text(t(lang, "move_time", date=nice_date(day, lang), h=t(lang, "hours_n", n=h)),
                              reply_markup=ikb([btns[i:i + 3] for i in range(0, len(btns), 3)]))
    await c.answer()


@router.callback_query(F.data.startswith("mvt:"))
async def move_time(c: CallbackQuery, bot: Bot):
    lang = user_lang(c.from_user.id, c.from_user.language_code)
    _, bid, ds, s = c.data.split(":")
    b = own_active(c, int(bid))
    if not b or not can_change(b):
        await c.answer(t(lang, "too_late", h=cfg.CHANGE_BEFORE_HOURS, phone=cfg.PHONE), show_alert=True)
        return
    old = f"{datetime.fromisoformat(b['start']):%d.%m %H:%M}"
    start = datetime.strptime(ds, "%Y%m%d") + timedelta(minutes=int(s))
    end = start + timedelta(hours=hours_of(b))
    if start <= now() or not db.move_if_free(b["id"], start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"),
                                             gap=cfg.CLEANUP_MIN):
        await c.answer(t(lang, "move_fail"), show_alert=True)
        return
    b = db.get(b["id"])
    await c.message.edit_text(t(lang, "moved") + "\n\n" + card(b, lang))
    await notify_admins(bot, f"🔁 <b>Mijoz bronni ko'chirdi №{b['id']}</b> (oldin: {old})\n\n{card(b, for_admin=True)}",
                        admin_markup(b))
    await c.answer()


@router.message(F.text.in_(all_texts("btn_book")))
@router.message(Command("bron"))
async def book_fallback(m: Message):
    """Bron sahifasi ochilmaganda (masalan, server manzili hali yo'q)."""
    lang = user_lang(m.from_user.id, m.from_user.language_code)
    if WEBAPP_URL:
        await m.answer(t(lang, "btn_book"), reply_markup=ikb([[(t(lang, "btn_book"), "go_book")]], lang))
    else:
        await m.answer(t(lang, "webapp_off", phone=cfg.PHONE))


@router.callback_query(F.data.startswith("ucancel:"))
async def user_cancel(c: CallbackQuery, bot: Bot):
    lang = user_lang(c.from_user.id, c.from_user.language_code)
    b = db.get(int(c.data.split(":")[1]))
    if not b or b["user_id"] != c.from_user.id or b["status"] not in db.ACTIVE:
        await c.answer(t(lang, "cannot_cancel"), show_alert=True)
        return
    if not can_change(b):
        await c.answer(t(lang, "too_late", h=cfg.CHANGE_BEFORE_HOURS, phone=cfg.PHONE), show_alert=True)
        return
    db.set_status(b["id"], "cancelled")
    b = db.get(b["id"])
    await c.message.edit_text(f"{card(b, lang)}\n{LINE}\n{t(lang, 'cancelled')}")
    await notify_admins(bot, f"🚫 <b>Mijoz bronni bekor qildi №{b['id']}</b>\n\n{card(b, for_admin=True)}")
    await c.answer(t(lang, "cancelled"))


@router.callback_query(F.data.startswith("photos:"))
async def show_photos(c: CallbackQuery, bot: Bot):
    await c.answer()
    k = c.data.split(":")[1]
    files = room_photos(k)
    if files:
        media = [InputMediaPhoto(media=FSInputFile(p)) for p in files]
        media[0].caption = f"<b>{rname(k, user_lang(c.from_user.id))}</b>"
        await bot.send_media_group(c.message.chat.id, media)


# ═════════════ adminlar (o'zbekcha) ═════════════

@router.message(Command("admin"))
async def cmd_admin(m: Message, command: CommandObject):
    if command.args:
        try:
            await m.delete()  # kalit chatda ko'rinib qolmasin
        except Exception:
            pass
        ok, msg = try_owner_login(m.from_user.id, m.from_user.full_name, command.args)
        await m.answer(("✅ " if ok else "") + msg + ".")
        if not ok:
            return
    if not is_admin(m.from_user.id):
        return
    owner = is_owner(m.from_user.id)
    await m.answer(
        f"<b>Admin paneli</b>{' · asosiy admin' if owner else ''}\n\n/bugun — bugungi bronlar\n/ertaga — ertangi\n"
        "/hafta — 7 kunlik\n/statistika — obunachilar va daromad\n/export — barcha bronlar (Excel)\n"
        "/adminlar — adminlar ro'yxati" + ("" if owner else "\n/chiqish — adminlikdan chiqish"),
        reply_markup=ikb([[("Barcha bronlarni ochish", "go_admin")], [("📊 Statistika", "adm_stats")]]
                         + ([[("Admin qo'shish", "adm_invite")], [("Adminlarni boshqarish", "adm_list")]] if owner else [])))


@router.message(Command("statistika", "stat", "stats"))
async def cmd_stats(m: Message):
    if is_admin(m.from_user.id):
        await m.answer(stats_text())


@router.callback_query(F.data == "adm_stats")
async def cb_stats(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    await c.message.answer(stats_text())
    await c.answer()


def admins_view(owner_view: bool):
    rows = db.admins_list()
    text = "<b>Adminlar</b>\n\n" + "\n".join(
        f"{'★' if r['role'] == 'owner' else '•'} {escape(r['name'] or '—')}"
        f"{' — asosiy admin' if r['role'] == 'owner' else ''}" for r in rows)
    kb = None
    if owner_view:
        btns = [[(f"✕ {r['name'] or r['user_id']} ni o'chirish", f"adm_rm:{r['user_id']}")]
                for r in rows if r["role"] != "owner"]
        kb = ikb(btns + [[("Admin qo'shish", "adm_invite")]])
    return text, kb


@router.message(Command("adminlar"))
async def cmd_admins(m: Message):
    if not is_admin(m.from_user.id):
        return
    text, kb = admins_view(is_owner(m.from_user.id))
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data == "adm_list")
async def cb_admins(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    text, kb = admins_view(is_owner(c.from_user.id))
    await c.message.answer(text, reply_markup=kb)
    await c.answer()


@router.callback_query(F.data == "adm_invite")
async def cb_invite(c: CallbackQuery):
    if not is_owner(c.from_user.id):
        await c.answer("Adminni faqat asosiy admin qo'sha oladi", show_alert=True)
        return
    link = new_invite_link(c.from_user.id)
    await c.message.answer(
        "<b>Admin qo'shish</b>\n\nQuyidagi havolani yangi xodimga yuboring. U havolani ochib "
        f"<b>Start</b> bosishi bilan admin bo'ladi.\n\n<code>{link}</code>\n\n"
        f"<i>Havola bir martalik va {cfg.INVITE_HOURS} soat amal qiladi.</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="Havolani yuborish", url=f"https://t.me/share/url?url={link}")]]))
    await c.answer()


@router.callback_query(F.data.startswith("adm_rm:"))
async def cb_remove_admin(c: CallbackQuery, bot: Bot):
    if not is_owner(c.from_user.id):
        await c.answer("Faqat asosiy admin uchun", show_alert=True)
        return
    uid = int(c.data.split(":")[1])
    if db.remove_admin(uid):
        await c.answer("Admin o'chirildi")
        try:
            await bot.send_message(uid, "Siz adminlar ro'yxatidan chiqarildingiz.")
        except Exception:
            pass
    else:
        await c.answer("O'chirib bo'lmadi", show_alert=True)
    text, kb = admins_view(True)
    await c.message.edit_text(text, reply_markup=kb)


@router.message(Command("chiqish"))
async def cmd_leave(m: Message):
    if is_owner(m.from_user.id):
        await m.answer("Asosiy admin chiqib keta olmaydi.")
        return
    if db.remove_admin(m.from_user.id):
        await m.answer("Siz adminlikdan chiqdingiz.")


@router.callback_query(F.data.startswith("adm:"))
async def admin_decide(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Faqat xodimlar uchun", show_alert=True)
        return
    _, action, bid = c.data.split(":")
    status = "confirmed" if action == "ok" else "rejected"
    b = await apply_decision(bot, int(bid), status, c.from_user.full_name)
    if not b:
        await c.answer("Bu bron allaqachon ko'rib chiqilgan", show_alert=True)
        b = db.get(int(bid))
        if b:
            await c.message.edit_reply_markup(reply_markup=admin_markup(b))
        return
    await c.message.edit_text(f"{db.STATUS_UZ[status]} №{b['id']} · {escape(c.from_user.full_name)}\n\n"
                              f"{card(b, for_admin=True)}", reply_markup=admin_markup(b))
    await c.answer("Saqlandi")


@router.callback_query(F.data.startswith("ig:"))
async def admin_insta(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Faqat xodimlar uchun", show_alert=True)
        return
    _, action, bid = c.data.split(":")
    b = await apply_insta(bot, int(bid), action == "ok")
    if not b:
        await c.answer("Instagram allaqachon tekshirilgan", show_alert=True)
        return
    await c.message.edit_text(f"📸 Instagram tekshirildi · {escape(c.from_user.full_name)}\n\n{card(b, for_admin=True)}",
                              reply_markup=admin_markup(b))
    await c.answer("Saqlandi, mijozga xabar yuborildi")


async def send_list(m: Message, start: datetime, end: datetime, title: str):
    if not is_admin(m.from_user.id):
        return
    rows = db.between(start, end)
    if not rows:
        await m.answer(f"{title}: bron yo'q.")
        return
    total = sum(b["price"] for b in rows if b["status"] == "confirmed")
    await m.answer(f"<b>{title}</b> — {len(rows)} ta bron\nTasdiqlanganlar: {money(total)}")
    for b in rows:
        await m.answer(f"№{b['id']} · {db.STATUS_UZ.get(b['status'])}\n\n{card(b, for_admin=True)}",
                       reply_markup=admin_markup(b))


@router.message(Command("bugun"))
async def cmd_today(m: Message):
    await send_list(m, today0(), today0() + timedelta(days=1), "Bugungi bronlar")


@router.message(Command("ertaga"))
async def cmd_tomorrow(m: Message):
    d = today0() + timedelta(days=1)
    await send_list(m, d, d + timedelta(days=1), "Ertangi bronlar")


@router.message(Command("hafta"))
async def cmd_week(m: Message):
    await send_list(m, today0(), today0() + timedelta(days=7), "7 kunlik bronlar")


@router.message(Command("export"))
async def cmd_export(m: Message):
    if not is_admin(m.from_user.id):
        return
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["№", "Holat", "Joy", "Seans", "Boshlanish", "Tugash", "Kishi", "Narx", "Chegirma %",
                "Ism", "Telefon", "Instagram", "Instagram holati", "Telegram", "Til", "Baho", "Fikr", "Yaratilgan"])
    for b in db.all_rows():
        w.writerow([b["id"], db.STATUS_UZ.get(b["status"], b["status"]), rname(b["room"]),
                    cfg.GENDERS.get(b["gender"] or "", ""), b["start"], b["end"], b["people"], b["price"],
                    b["discount"] or 0, b["name"], b["phone"], b["instagram"] or "", b["insta_status"] or "",
                    b["username"] or "", b["lang"] or "", b["rating"] or "", b["feedback"] or "", b["created"]])
    await m.answer_document(BufferedInputFile(buf.getvalue().encode("utf-8-sig"), filename=f"bronlar_{now():%Y%m%d}.csv"))


# ═════════════ eslatma va baho ═════════════

async def scheduler(bot: Bot):
    """2 soat oldin eslatma, tashrifdan 1 soat keyin baho so'rash.

    Bazaga faqat bron o'zgarganda yoki navbatdagi xabar vaqti kelganda murojaat qiladi —
    har daqiqada so'rash Neon'ni uxlatmay, oylik bepul limitni tugatib qo'ygan edi.
    """
    before, after = timedelta(hours=cfg.REMIND_BEFORE_HOURS), timedelta(hours=1)
    wake = now()
    while True:
        if now() < wake and not db.bookings_changed.is_set():
            await asyncio.sleep(30)
            continue
        db.bookings_changed.clear()
        try:
            for b in db.due_reminders(now(), before):
                db.set_field(b["id"], "reminded", 1)
                lang = b["lang"] or DEFAULT
                start = datetime.fromisoformat(b["start"])
                when = t(lang, "today") if start.date() == now().date() else t(lang, "tomorrow")
                await tell_user(bot, b, t(lang, "remind", when=when, time=f"{start:%H:%M}", room=rname(b["room"], lang),
                                          people=t(lang, "people_n", n=b["people"]), phone=cfg.PHONE),
                                ikb(map_buttons(lang)) if cfg.LOCATION else None)
            for b in db.due_reviews(now(), after):
                db.set_field(b["id"], "asked_review", 1)
                lang = b["lang"] or DEFAULT
                await tell_user(bot, b, t(lang, "review_q", name=escape(b["name"])),
                                ikb([[("⭐" * n, f"rate:{b['id']}:{n}")] for n in range(5, 0, -1)]))
            limit = now() + timedelta(hours=6)  # ehtiyot uchun kuniga bir necha marta baribir tekshiramiz
            wake = min(db.next_event(now(), before, after) or limit, limit)
        except Exception:
            logging.exception("Scheduler xatosi")
            wake = now() + timedelta(minutes=5)
        await asyncio.sleep(30)


@router.callback_query(F.data.startswith("rate:"))
async def rate(c: CallbackQuery, state: FSMContext, bot: Bot):
    _, bid, n = c.data.split(":")
    b = db.get(int(bid))
    if not b or b["user_id"] != c.from_user.id:
        await c.answer()
        return
    n = int(n)
    lang = b["lang"] or DEFAULT
    db.set_field(b["id"], "rating", n)
    await notify_admins(bot, f"{'⭐' * n} baho · №{b['id']} · {escape(b['name'])} ({escape(b['phone'])})")
    if n >= 4:
        await c.message.edit_text(f"{'⭐' * n}\n\n{t(lang, 'review_hi')}",
                                  reply_markup=ikb([[("Instagram", cfg.INSTAGRAM_URL)], [(t(lang, "book_again"), "go_book")]], lang))
    else:
        await state.set_state(Feedback.text)
        await state.update_data(fb_id=b["id"])
        await c.message.edit_text(f"{'⭐' * n}\n\n{t(lang, 'review_lo')}")
    await c.answer()


@router.message(Feedback.text, F.text)
async def feedback_text(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    b = db.get(data["fb_id"])
    lang = b["lang"] or DEFAULT
    db.set_field(b["id"], "feedback", m.text[:1000])
    await notify_admins(bot, f"💬 <b>Mijoz fikri</b> · №{b['id']} · {escape(b['name'])} ({escape(b['phone'])})\n"
                             f"{'⭐' * (b['rating'] or 0)}\n\n{escape(m.text[:1000])}")
    await m.answer(t(lang, "feedback_thanks"), reply_markup=main_menu(lang))


# ═════════════ Mini App serveri ═════════════

ERR = {
    "open_in_tg": {"uz": "Iltimos, sahifani Telegram ichida, bot orqali oching", "ru": "Откройте страницу внутри Telegram через бота", "en": "Please open this page inside Telegram via the bot"},
    "bad": {"uz": "Ma'lumotlar to'liq emas", "ru": "Данные неполные", "en": "Some details are missing"},
    "busy": {"uz": "Bu vaqt band yoki seansingizga to'g'ri kelmaydi. Boshqa vaqtni tanlang", "ru": "Это время занято или не подходит для вашего сеанса. Выберите другое", "en": "This time is taken or outside your session. Please pick another"},
    "taken_now": {"uz": "Bu vaqtni hozirgina boshqa mehmon band qildi. Boshqa vaqtni tanlang", "ru": "Это время только что забронировал другой гость. Выберите другое", "en": "Someone just booked this time. Please pick another"},
    "fill": {"uz": "Ism va telefon raqamini to'liq yozing", "ru": "Укажите имя и полный номер телефона", "en": "Please enter your name and full phone number"},
    "bad_handle": {"uz": "Instagram username noto'g'ri. Masalan: @aziza_007", "ru": "Неверный username Instagram. Например: @aziza_007", "en": "Invalid Instagram username. Example: @aziza_007"},
    "handle_taken": {"uz": "Bu Instagram akkaunt boshqa mijoz nomiga bog'langan. Chegirma bir akkauntga bir kishiga beriladi", "ru": "Этот Instagram уже привязан к другому гостю. Скидка — один аккаунт на одного человека", "en": "This Instagram account is linked to another guest. One account per person"},
}


def err_t(key: str, lang: str) -> str:
    return ERR[key].get(lang) or ERR[key]["uz"]


def check_init_data(init_data: str) -> dict | None:
    """Telegram imzosini tekshiradi; to'g'ri bo'lsa foydalanuvchini qaytaradi."""
    try:
        pairs = dict(parse_qsl(init_data, strict_parsing=True))
    except ValueError:
        return None
    received = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", cfg.BOT_TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), received):
        return None
    return json.loads(pairs.get("user", "{}"))


def booking_json(b, lang: str = "uz") -> dict:
    s, e = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
    return {
        "id": b["id"], "status": b["status"], "room": rname(b["room"], lang),
        "gender": GENDERS[lang].get(b["gender"] or "", "") if b["room"] in cfg.ROOMS and not is_mixed(b["room"]) else "",
        "date": f"{s:%Y-%m-%d}", "date_text": nice_date(s, lang), "time": f"{s:%H:%M} – {e:%H:%M}",
        "people": b["people"], "price": b["price"], "discount": b["discount"] or 0, "name": b["name"],
        "phone": b["phone"], "username": b["username"], "instagram": b["instagram"], "insta_status": b["insta_status"],
        "source": b["source"] or "client",
    }


def make_web_app(bot: Bot) -> web.Application:
    app = web.Application(client_max_size=25 * 1024 ** 2)  # jamoa: rasm yuklash uchun

    def err(text, code=400):
        return web.json_response({"error": text}, status=code)

    async def body_user(req):
        try:
            d = await req.json()
        except Exception:
            return None, None
        return d, check_init_data(d.get("initData", ""))

    async def index(_):
        return web.FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    async def call_page(req):
        """Ochilishi bilan telefonda raqam terish oynasini chiqaradi; brauzer to'xtatsa — katta tugma bor."""
        lang = norm(req.query.get("lang"))
        tel = "tel:" + re.sub(r"[^+\d]", "", cfg.PHONE)
        return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{cfg.SAUNA_NAME}</title>
<body style="margin:0;min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:22px;
padding:24px;box-sizing:border-box;background:#0f0d0b;color:#efe9e1;font:18px/1.5 system-ui,sans-serif;text-align:center">
<div>{t(lang, "call_text", phone="").strip().replace(chr(10), "<br>")}</div>
<a href="{tel}" style="background:#cfa57b;color:#17120d;padding:18px 28px;border-radius:16px;text-decoration:none;font-weight:600">{t(lang, "call_now")}<br>{cfg.PHONE}</a>
<script>location.href="{tel}"</script></body></html>""")

    async def api_config(_):
        rooms = {}
        for k, r in cfg.ROOMS.items():
            photos = room_photos(k)
            sched = {g: window(k, g) for g in (["all"] if is_mixed(k) else list(r["schedule"]))}
            rooms[k] = {"name": r["name"], "desc": r["desc"], "pricing": r["pricing"], "price_2h": r["price_2h"],
                        "capacity": r["capacity"], "schedule": sched, "mixed": is_mixed(k),
                        "included_people": r.get("included_people"), "extra_person": r.get("extra_person", 0),
                        "photo": f"photos/{k}/{photos[0].name}" if photos else None,
                        "photos": [f"photos/{k}/{p.name}" for p in photos]}
        return web.json_response({
            "included": cfg.INCLUDED, "address": cfg.ADDRESS, "map": getattr(cfg, "MAP_URL", ""),
            "gallery": [f"gallery/{p.name}" for p in sorted((ASSETS / "gallery").glob("*.jpg"))],
            "rooms": rooms, "today": f"{today0():%Y-%m-%d}", "days_ahead": cfg.DAYS_AHEAD,
            "step": cfg.SLOT_STEP_MIN, "durations": cfg.DURATIONS, "discount": cfg.INSTAGRAM_DISCOUNT,
            "instagram": cfg.INSTAGRAM_URL, "phone": cfg.PHONE,
        })

    async def api_slots(req):
        room, gender, date = req.query.get("room"), req.query.get("gender"), req.query.get("date", "")
        if room not in cfg.ROOMS or gender not in cfg.GENDERS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            return err("bad request")
        day = datetime.strptime(date, "%Y-%m-%d")
        # admin=1 — tanaffussiz (telefon orqali kelgan ketma-ket bronlarni ham kiritish mumkin)
        grid = day_grid(room, gender, day, gap=0 if req.query.get("admin") else cfg.CLEANUP_MIN)
        return web.json_response({"slots": [{"start": s, "durations": d} for s, d in grid if d],
                                  "busy": [s for s, d in grid if not d]})

    async def api_lang(req):
        d, user = await body_user(req)
        if user and d.get("lang") in LANGS:
            db.set_lang(user["id"], d["lang"])
        return web.json_response({"ok": True})

    async def api_insta_check(req):
        """Username oldindan tekshiriladi: chegirma beriladimi va tekshiruv kerakmi."""
        d, user = await body_user(req)
        lang = norm((d or {}).get("lang"))
        if not user:
            return err(err_t("open_in_tg", lang), 403)
        handle = str(d.get("instagram") or "").strip().lstrip("@").lower()
        if not HANDLE_RE.match(handle):
            return err(err_t("bad_handle", lang))
        with db.conn() as c:
            r = c.one("SELECT user_id, status FROM insta WHERE handle=?", (handle,))
        if r and r[0] != user["id"]:
            return err(err_t("handle_taken", lang), 409)
        return web.json_response({"status": r[1] if r else "new"})

    async def api_book(req):
        d, user = await body_user(req)
        if d is None:
            return err("bad request")
        lang = norm(d.get("lang"))
        if not user:
            return err(err_t("open_in_tg", lang), 403)
        room, gender = d.get("room"), d.get("gender")
        if room not in cfg.ROOMS or gender not in cfg.GENDERS:
            return err(err_t("bad", lang))
        r = cfg.ROOMS[room]
        try:
            day = datetime.strptime(str(d.get("date")), "%Y-%m-%d")
            start_min, hours, people = int(d["start"]), int(d["hours"]), int(d["people"])
        except Exception:
            return err(err_t("bad", lang))
        if not 0 <= (day - today0()).days < cfg.DAYS_AHEAD or not 1 <= people <= r["capacity"]:
            return err(err_t("bad", lang))
        if hours not in dict(day_slots(room, gender, day)).get(start_min, []):
            return err(err_t("busy", lang), 409)
        name = str(d.get("name", "")).strip()[:60]
        digits = "".join(ch for ch in str(d.get("phone", "")) if ch.isdigit())
        if not name or len(digits) < 12:
            return err(err_t("fill", lang))
        # Instagram chegirmasi: username formati → bitta akkaunt bitta mijozga → avval tasdiqlangan bo'lsa darhol
        insta, insta_status = None, None
        raw = str(d.get("instagram") or "").strip().lstrip("@").lower()
        if raw:
            if not HANDLE_RE.match(raw):
                return err(err_t("bad_handle", lang))
            st = db.claim_handle(raw, user["id"], now() - timedelta(days=cfg.INSTAGRAM_RECHECK_DAYS))
            if st == "taken":
                return err(err_t("handle_taken", lang), 409)
            if st == "rejected":          # oldin topilmagan — yana tekshirib ko'ramiz
                db.set_handle_status(raw, "claimed")
                st = "claimed"
            insta, insta_status = "@" + raw, st
        db.set_lang(user["id"], lang)
        start = day + timedelta(minutes=start_min)
        b = await create_booking(bot, user_id=user["id"], username=user.get("username"), name=name,
                                 phone="+" + digits, room=room, gender=gender, start=start, hours=hours,
                                 people=people, instagram=insta, insta_status=insta_status, lang=lang)
        if not b:
            return err(err_t("taken_now", lang), 409)
        await tell_user(bot, b, t(lang, "received", name=escape(name), id=b["id"]) + "\n\n" + card(b, lang)
                        + f"\n{LINE}\n" + breakdown(room, hours, people, b["discount"] or 0, lang)
                        + f"\n\n<i>{t(lang, 'rules', h=cfg.CHANGE_BEFORE_HOURS)}</i>", main_menu(lang))
        return web.json_response({"booking": booking_json(b, lang)})

    async def api_me(req):
        _, user = await body_user(req)
        if user:  # bron sahifasini ochgan odam ham obunachi sifatida hisoblanadi
            db.touch_user(user["id"], " ".join(filter(None, [user.get("first_name"), user.get("last_name")])),
                          user.get("username"), now())
        return web.json_response({"admin": bool(user and is_admin(user["id"])),
                                  "owner": bool(user and is_owner(user["id"]))})

    async def api_admin_login(req):
        d, user = await body_user(req)
        if not user:
            return err("Sahifani Telegram ichida oching", 403)
        await asyncio.sleep(1)  # kalitni tanlab topishni sekinlashtiradi
        name = " ".join(filter(None, [user.get("first_name"), user.get("last_name")]))
        ok, msg = try_owner_login(user["id"], name, str(d.get("key", "")))
        if not ok:
            return err(msg, 403)
        return web.json_response({"ok": True, "message": msg, "owner": True})

    async def admin_only(req, owner=False):
        d, user = await body_user(req)
        good = user and (is_owner(user["id"]) if owner else is_admin(user["id"]))
        return (d, user) if good else (None, None)

    async def api_admin_list(req):
        _, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        return web.json_response({"bookings": [booking_json(b) for b in db.upcoming(now())]})

    async def api_admin_decide(req):
        d, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        status = {"ok": "confirmed", "no": "rejected"}.get(d.get("action"))
        if not status:
            return err("Noto'g'ri amal")
        b = await apply_decision(bot, int(d.get("id", 0)), status, user.get("first_name", "admin"))
        if not b:
            return err("Bu bron allaqachon ko'rib chiqilgan", 409)
        return web.json_response({"booking": booking_json(b)})

    async def api_admin_insta(req):
        d, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        b = await apply_insta(bot, int(d.get("id", 0)), bool(d.get("ok")))
        if not b:
            return err("Instagram allaqachon tekshirilgan", 409)
        return web.json_response({"booking": booking_json(b)})

    def parse_day(s: str):
        try:
            day = datetime.strptime(str(s), "%Y-%m-%d")
        except ValueError:
            return None
        return day if 0 <= (day - today0()).days <= cfg.ADMIN_DAYS_AHEAD else None

    async def api_admin_add(req):
        """Telefon orqali / joyida kelgan bronni admin qo'shadi — darhol tasdiqlangan."""
        d, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        room = d.get("room")
        if room not in cfg.ROOMS:
            return err("Joy tanlanmagan")
        gender = d.get("gender") if d.get("gender") in cfg.GENDERS else "erkak"
        day = parse_day(d.get("date"))
        try:
            start_min, hours, people = int(d["start"]), int(d["hours"]), int(d["people"])
        except Exception:
            return err("Ma'lumotlar to'liq emas")
        if not day or not 1 <= people <= cfg.ROOMS[room]["capacity"]:
            return err("Sana yoki kishi soni noto'g'ri")
        if hours not in dict(day_slots(room, gender, day, gap=0)).get(start_min, []):
            return err("Bu vaqt band yoki seansga to'g'ri kelmaydi", 409)
        name = str(d.get("name") or "").strip()[:60] or "Mijoz"
        phone = str(d.get("phone") or "").strip()[:30] or "—"
        start = day + timedelta(minutes=start_min)
        _, price = price_for(room, hours, people, 0)
        bid = db.add_if_free(user_id=0, username=None, name=name, phone=phone, room=room, gender=gender,
                             start=start.isoformat(timespec="minutes"),
                             end=(start + timedelta(hours=hours)).isoformat(timespec="minutes"),
                             people=people, price=price, created=now().isoformat(timespec="minutes"),
                             status="confirmed", source="admin", lang="uz")
        if not bid:
            return err("Bu vaqtni hozirgina boshqa mehmon band qildi", 409)
        b = db.get(bid)
        await notify_admins(bot, f"📞 <b>Admin bron qo'shdi №{bid}</b> · {escape(user.get('first_name', ''))}\n\n{card(b, for_admin=True)}")
        return web.json_response({"booking": booking_json(b)})

    async def api_admin_block(req):
        """Vaqtni yopish (ta'mir, bayram...). Ichida faol bron bo'lsa — yopilmaydi, ro'yxati qaytadi."""
        d, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        rooms = list(cfg.ROOMS) if d.get("room") == "all" else [d.get("room")]
        if any(r not in cfg.ROOMS for r in rooms):
            return err("Joy tanlanmagan")
        day = parse_day(d.get("date"))
        try:
            a, z = int(d.get("from", 0)), int(d.get("to", 26 * 60))
        except Exception:
            return err("Vaqt noto'g'ri")
        if not day or not 0 <= a < z <= 30 * 60:
            return err("Sana yoki vaqt noto'g'ri")
        s, e = (day + timedelta(minutes=a)).isoformat(timespec="minutes"), (day + timedelta(minutes=z)).isoformat(timespec="minutes")
        busy = [b for r in rooms for b in db.clashes(r, s, e)]
        if busy:
            lst = "; ".join(f"№{b['id']} {datetime.fromisoformat(b['start']):%H:%M} {b['name']}" for b in busy[:5])
            return err(f"Bu oraliqda bronlar bor: {lst}. Avval ularni hal qiling.", 409)
        reason = str(d.get("reason") or "").strip()[:60] or "Yopiq"
        ids = [db.add_if_free(user_id=0, username=None, name=reason, phone="—", room=r, start=s, end=e, people=0,
                              price=0, created=now().isoformat(timespec="minutes"), status="confirmed", source="block")
               for r in rooms]
        await notify_admins(bot, f"⛔ <b>Vaqt yopildi</b> · {escape(user.get('first_name', ''))}\n"
                                 f"{', '.join(rname(r) for r in rooms)}\n{nice_date(day)}, {fmt_min(a)} – {fmt_min(z)}\nSabab: {escape(reason)}")
        return web.json_response({"ok": True, "ids": ids})

    async def api_admin_unblock(req):
        d, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        b = db.get(int(d.get("id", 0)))
        if not b or b["source"] not in ("block", "admin") or b["status"] not in db.ACTIVE:
            return err("Topilmadi")
        db.set_status(b["id"], "cancelled")
        return web.json_response({"ok": True})

    async def api_admins(req):
        _, user = await admin_only(req, owner=True)
        if not user:
            return err("Faqat asosiy admin uchun", 403)
        return web.json_response({"admins": [{"id": r["user_id"], "name": r["name"], "owner": r["role"] == "owner"}
                                             for r in db.admins_list()]})

    async def api_invite(req):
        _, user = await admin_only(req, owner=True)
        if not user:
            return err("Faqat asosiy admin uchun", 403)
        return web.json_response({"link": new_invite_link(user["id"]), "hours": cfg.INVITE_HOURS})

    async def api_remove(req):
        d, user = await admin_only(req, owner=True)
        if not user:
            return err("Faqat asosiy admin uchun", 403)
        uid = int(d.get("id", 0))
        if not db.remove_admin(uid):
            return err("Bu adminni o'chirib bo'lmaydi")
        try:
            await bot.send_message(uid, "Siz adminlar ro'yxatidan chiqarildingiz.")
        except Exception:
            pass
        return web.json_response({"ok": True})

    app.router.add_get("/", index)
    app.router.add_get("/call", call_page)
    app.router.add_get("/api/config", api_config)
    app.router.add_get("/api/slots", api_slots)
    app.router.add_post("/api/lang", api_lang)
    app.router.add_post("/api/insta", api_insta_check)
    app.router.add_post("/api/book", api_book)
    app.router.add_post("/api/me", api_me)
    app.router.add_post("/api/admin/login", api_admin_login)
    app.router.add_post("/api/admin/list", api_admin_list)
    app.router.add_post("/api/admin/decide", api_admin_decide)
    app.router.add_post("/api/admin/insta", api_admin_insta)
    async def api_admin_stats(req):
        _, user = await admin_only(req)
        if not user:
            return err("Ruxsat yo'q", 403)
        s = db.stats(now())
        s["rating"] = list(s["rating"])
        return web.json_response(s)

    app.router.add_post("/api/admin/stats", api_admin_stats)
    app.router.add_post("/api/admin/add", api_admin_add)
    app.router.add_post("/api/admin/block", api_admin_block)
    app.router.add_post("/api/admin/unblock", api_admin_unblock)
    app.router.add_post("/api/admin/admins", api_admins)
    app.router.add_post("/api/admin/invite", api_invite)
    app.router.add_post("/api/admin/remove", api_remove)
    PHOTOS.mkdir(parents=True, exist_ok=True)
    app.router.add_static("/photos/", PHOTOS, show_index=False)
    (ASSETS / "gallery").mkdir(parents=True, exist_ok=True)
    app.router.add_static("/gallery/", ASSETS / "gallery", show_index=False)
    try:  # Bravo jamoasi (/jamoa) — xato bo'lsa ham bot ishlayveradi
        import jamoa
        jamoa.register(app)
    except Exception:
        logging.exception("jamoa ulanmadi")
    return app


async def start_tunnel() -> str:
    """tools/cloudflared.exe bo'lsa, vaqtinchalik https manzil ochadi (faqat kompyuterda sinash uchun)."""
    exe = Path(__file__).with_name("tools") / "cloudflared.exe"
    exe = str(exe) if exe.exists() else shutil.which("cloudflared")
    if not exe:
        return ""
    proc = await asyncio.create_subprocess_exec(
        exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{cfg.WEB_PORT}",
        stdout=subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 40
    while loop.time() < deadline:
        line = await asyncio.wait_for(proc.stderr.readline(), timeout=40)
        if not line:
            break
        found = re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com", line)
        if found:
            async def drain():
                while await proc.stderr.readline():
                    pass
            asyncio.create_task(drain())
            await asyncio.sleep(4)
            return found.group().decode()
    return ""


async def keep_awake(url: str):
    """Bepul serverlar (Render) 15 daqiqa so'rov bo'lmasa uxlaydi — har 10 daqiqada o'zimizga signal."""
    import aiohttp
    while True:
        await asyncio.sleep(600)
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url + "/health", timeout=aiohttp.ClientTimeout(total=30)) as r:
                    logging.info("keep-alive: %s", r.status)
        except Exception as e:
            logging.warning("keep-alive xatosi: %s", e)


async def maintenance():
    """Disk yo'q payt: bron qabul qilinmaydi. 503 — Telegram xabarlarni saqlab, keyin qayta yuboradi."""
    page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            "<body style='font:18px sans-serif;text-align:center;padding:20vh 24px'>"
            f"Texnik ishlar ketmoqda, tez orada qaytamiz.<br>Bron uchun: {cfg.PHONE}")

    async def busy(_):
        return web.Response(status=503, text=page, content_type="text/html")
    app = web.Application()
    app.router.add_get("/health", lambda _: web.Response(text="ok"))
    app.router.add_route("*", "/{path:.*}", busy)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()
    await asyncio.Event().wait()


async def main():
    global WEBAPP_URL, BOT_USERNAME
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.getenv("RENDER") and not db.PG and not os.path.ismount(db.DB_PATH.parent):
        logging.error("Doimiy disk ulanmagan: %s — bronlar o'chib ketadi, faqat texnik sahifa ishlaydi", db.DB_PATH.parent)
        return await maintenance()
    db.init()
    logging.info("Baza: %s", "Postgres (doimiy)" if db.PG else f"SQLite fayl {db.DB_PATH}")
    bot = Bot(cfg.BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    BOT_USERNAME = (await bot.me()).username
    dp = Dispatcher()
    dp.include_router(router)
    dp.update.outer_middleware(TrackUsers())

    # Serverda (Render) tashqi manzil bor → webhook: Telegram o'zi bizga yozadi (uxlagan serverni ham uyg'otadi)
    public = cfg.WEBAPP_URL or os.getenv("RENDER_EXTERNAL_URL", "")
    app = make_web_app(bot)
    app.router.add_get("/health", lambda _: web.Response(text="ok"))
    hook_secret = hashlib.sha256(("hook" + cfg.BOT_TOKEN).encode()).hexdigest()[:40]
    if public:
        from aiogram.webhook.aiohttp_server import SimpleRequestHandler
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=hook_secret).register(app, path="/tg/webhook")

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, cfg.WEB_HOST, cfg.WEB_PORT).start()
    logging.info("Veb server: %s:%s", cfg.WEB_HOST, cfg.WEB_PORT)
    WEBAPP_URL = (public or await start_tunnel()).rstrip("/")
    if WEBAPP_URL:
        logging.info("Mini App manzili: %s", WEBAPP_URL)
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Bron", web_app=WebAppInfo(url=WEBAPP_URL + "/")))
    else:
        logging.warning("Mini App uchun https manzil yo'q")

    for lang in LANGS:
        code = None if lang == DEFAULT else lang
        await bot.set_my_commands([BotCommand(command="start", description=t(lang, "btn_book")),
                                   BotCommand(command="til", description=t(lang, "btn_lang"))], language_code=code)
        await bot.set_my_short_description(t(lang, "placeholder"), language_code=code)
    asyncio.create_task(scheduler(bot))

    if public:
        await bot.set_webhook(WEBAPP_URL + "/tg/webhook", secret_token=hook_secret,
                              allowed_updates=dp.resolve_used_update_types())
        logging.info("Webhook rejimi: %s/tg/webhook", WEBAPP_URL)
        if os.getenv("RENDER_EXTERNAL_URL"):
            asyncio.create_task(keep_awake(WEBAPP_URL))
        await asyncio.Event().wait()  # abadiy ishlaydi
    else:
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
