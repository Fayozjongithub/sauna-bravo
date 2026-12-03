"""Bravo Sauna — Telegram bron boti (aiogram 3) + Mini App serveri.

Mijoz: erkak/ayol → joy → kun → bo'sh vaqt → davomiylik → mehmonlar → chegirma → ism → telefon → tasdiq.
Oddiy saunada erkaklar va ayollar vaqti alohida, premiumda farqi yo'q (config.py → ROOMS[...]["schedule"]).
Bir vaqtga faqat bitta bron: db.add_if_free() tekshirish va yozishni bitta qulflangan tranzaksiyada qiladi.
Admin bo'lish: botga  /admin MAXFIY_KALIT  yoki bron sahifasida "Xodimlar uchun" → kalit.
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

from aiogram import Bot, Dispatcher, F, Router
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
    ReplyKeyboardRemove,
    WebAppInfo,
)
from aiohttp import web

import config as cfg
import db

TZ = ZoneInfo(cfg.TIMEZONE)
ASSETS = Path(__file__).with_name("assets")
PHOTOS = ASSETS / "rooms"   # assets/rooms/klassik/*.jpg, assets/rooms/premium/*.jpg
WEB_DIR = Path(__file__).with_name("webapp")
router = Router()

WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
WD_SHORT = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul",
          "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
LINE = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"

BTN_BOOK = "Joy band qilish"
BTN_PRICES = "Narxlar va vaqtlar"
BTN_MY = "Mening bronlarim"
BTN_CONTACT = "Manzil va aloqa"
STEPS = 8
WEBAPP_URL = ""  # ishga tushganda aniqlanadi (cfg.WEBAPP_URL yoki cloudflared tunnel)


class Booking(StatesGroup):
    gender = State()
    room = State()
    day = State()
    time = State()
    duration = State()
    people = State()
    insta = State()
    insta_name = State()
    name = State()
    phone = State()
    confirm = State()


class Feedback(StatesGroup):
    text = State()


# ═════════════ yordamchilar ═════════════

def now() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None)


def today0() -> datetime:
    return now().replace(hour=0, minute=0, second=0, microsecond=0)


def is_owner(uid: int) -> bool:
    return uid in cfg.OWNER_IDS or uid in db.owner_ids()


def is_admin(uid: int) -> bool:
    return is_owner(uid) or uid in cfg.ADMIN_IDS or uid in db.admin_ids()


BOT_USERNAME = ""  # ishga tushganda aniqlanadi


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


def money(x: int) -> str:
    return f"{int(x):,}".replace(",", " ") + " so'm"


def nice_date(d: datetime) -> str:
    return f"{d.day}-{MONTHS[d.month - 1]}, {WEEKDAYS[d.weekday()].lower()}"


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


def schedule_text(room: str, gender: str | None = None) -> str:
    sched = cfg.ROOMS[room]["schedule"]
    if "all" in sched:
        a, b = sched["all"]
        return f"Erkak-ayol farqi yo'q · {a} – {b}"
    if gender:
        a, b = sched[gender]
        return f"{cfg.GENDERS[gender]} vaqti · {a} – {b}"
    return " · ".join(f"{cfg.GENDERS[g]} {a} – {b}" for g, (a, b) in sched.items())


def day_slots(room: str, gender: str | None, day: datetime) -> list[tuple[int, list[int]]]:
    """Bo'sh boshlanish vaqtlari: [(daqiqa, [mumkin bo'lgan soatlar]), ...]."""
    w = window(room, gender)
    if not w:
        return []
    ws, we = w
    busy = db.intervals(room, day + timedelta(minutes=ws), day + timedelta(minutes=we))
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
        if durs:
            out.append((s, durs))
    return out


def price_for(room_key: str, hours: int, people: int, discount: int = 0) -> tuple[int, int]:
    """(chegirmasiz narx, yakuniy narx)"""
    r = cfg.ROOMS[room_key]
    base = r["price_2h"] * hours // 2
    if r["pricing"] == "per_person":
        base *= people
    return base, base * (100 - discount) // 100


def price_line(r: dict) -> str:
    who = "1 kishi uchun" if r["pricing"] == "per_person" else "butun zal uchun"
    return f"2 soat — <b>{money(r['price_2h'])}</b> · 1 soat — <b>{money(r['price_2h'] // 2)}</b> ({who})"


def breakdown(room_key: str, hours: int, people: int, discount: int) -> str:
    r = cfg.ROOMS[room_key]
    unit = r["price_2h"] * hours // 2
    base, final = price_for(room_key, hours, people, discount)
    s = (f"{money(unit)} × {people} kishi = {money(base)}" if r["pricing"] == "per_person"
         else f"{hours} soat, butun zal = {money(base)}")
    if discount:
        s += f"\nInstagram −{discount}%: −{money(base - final)}"
    return s + f"\n<b>Jami: {money(final)}</b>"


def main_menu() -> ReplyKeyboardMarkup:
    book = (KeyboardButton(text=BTN_BOOK, web_app=WebAppInfo(url=WEBAPP_URL)) if WEBAPP_URL
            else KeyboardButton(text=BTN_BOOK))
    return ReplyKeyboardMarkup(
        keyboard=[[book], [KeyboardButton(text=BTN_PRICES), KeyboardButton(text=BTN_MY)],
                  [KeyboardButton(text=BTN_CONTACT)]],
        resize_keyboard=True, input_field_placeholder="Bravo — sauna va basseyn",
    )


def ikb(rows) -> InlineKeyboardMarkup:
    out = []
    for row in rows:
        btns = []
        for t, d in row:
            if d.startswith("http"):
                btns.append(InlineKeyboardButton(text=t, url=d))
            elif d == "go_book" and WEBAPP_URL:
                btns.append(InlineKeyboardButton(text=t, web_app=WebAppInfo(url=WEBAPP_URL)))
            elif d == "go_admin" and WEBAPP_URL:
                btns.append(InlineKeyboardButton(text=t, web_app=WebAppInfo(url=WEBAPP_URL + "#admin")))
            elif d == "go_admin":
                continue
            else:
                btns.append(InlineKeyboardButton(text=t, callback_data=d))
        if btns:
            out.append(btns)
    return InlineKeyboardMarkup(inline_keyboard=out)


def chunk(items, n):
    return [items[i:i + n] for i in range(0, len(items), n)]


CANCEL = [("Bekor qilish", "cancel")]


def card(b, for_admin=True) -> str:
    start, end = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
    r = cfg.ROOMS.get(b["room"], {"name": b["room"]})
    hours = round((end - start).total_seconds() / 3600, 1)
    hours = int(hours) if hours == int(hours) else hours
    lines = [f"<b>{r['name']}</b>", LINE, f"Sana: {nice_date(start)}",
             f"Vaqt: {start:%H:%M} – {end:%H:%M} ({hours} soat)", f"Mehmonlar: {b['people']} kishi"]
    if b["gender"] and b["room"] in cfg.ROOMS and not is_mixed(b["room"]):
        lines.append(f"Seans: {cfg.GENDERS.get(b['gender'], b['gender'])} vaqti")
    if b["discount"]:
        lines.append(f"Instagram chegirmasi: −{b['discount']}%")
    lines.append(f"Narx: <b>{money(b['price'])}</b>")
    if for_admin:
        user = f" · @{b['username']}" if b["username"] else ""
        lines += [LINE, f"Mijoz: {escape(b['name'])}{user}", f"Telefon: <code>{escape(b['phone'])}</code>"]
        if b["instagram"]:
            lines.append(f"Instagram: {escape(b['instagram'])} <i>(obunani tekshiring)</i>")
    return "\n".join(lines)


def room_photos(key: str) -> list[Path]:
    folder = PHOTOS / key
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))[:10]


def map_buttons() -> list:
    if not cfg.LOCATION:
        return []
    lat, lon = cfg.LOCATION
    return [[("Xaritada ochish", f"https://yandex.uz/maps/?pt={lon},{lat}&z=17&l=map")],
            [("Taksi chaqirish", f"https://3.redirect.appmetrica.yandex.com/route?end-lat={lat}&end-lon={lon}"
                                 "&appmetrica_tracking_id=1178268795219780156")]]


# ═════════════ bron yaratish va admin qarori (chat va Mini App uchun umumiy) ═════════════

async def create_booking(bot: Bot, *, user_id, username, name, phone, room, gender, start: datetime,
                         hours: int, people: int, instagram: str | None):
    """Bron yaratadi (vaqt band bo'lsa None), adminlarga va mijozga xabar yuboradi."""
    disc = cfg.INSTAGRAM_DISCOUNT if instagram else 0
    _, final = price_for(room, hours, people, disc)
    end = start + timedelta(hours=hours)
    bid = db.add_if_free(
        user_id=user_id, username=username, name=name, phone=phone, room=room, gender=gender,
        start=start.isoformat(timespec="minutes"), end=end.isoformat(timespec="minutes"), people=people,
        price=final, created=now().isoformat(timespec="minutes"), instagram=instagram, discount=disc,
    )
    if not bid:
        return None
    b = db.get(bid)
    await notify_admins(
        bot, f"🔔 <b>YANGI BRON №{bid}</b>\n\n{card(b)}\n{LINE}\n{breakdown(room, hours, people, disc)}",
        ikb([[("✅ Tasdiqlash", f"adm:ok:{bid}"), ("❌ Rad etish", f"adm:no:{bid}")],
             [("Barcha bronlar", "go_admin")]]),
    )
    return b


async def apply_decision(bot: Bot, bid: int, status: str, who: str):
    """Admin qarori. Allaqachon ko'rib chiqilgan bo'lsa None qaytaradi."""
    b = db.get(bid)
    if not b or not db.decide(bid, status):
        return None
    if status == "confirmed" and datetime.fromisoformat(b["start"]) - now() <= timedelta(hours=cfg.REMIND_BEFORE_HOURS):
        db.set_field(bid, "reminded", 1)  # tasdiq xabarining o'zi eslatma bo'ladi
    b = db.get(bid)
    msg = ("✅ <b>Broningiz tasdiqlandi.</b> Sizni kutamiz.\n\n" if status == "confirmed"
           else f"Afsuski, bu vaqtga bronni tasdiqlay olmadik.\nBatafsil: {cfg.PHONE}\n\n")
    try:
        await bot.send_message(b["user_id"], msg + card(b, for_admin=False))
    except Exception:
        logging.exception("Mijozga xabar yuborib bo'lmadi")
    logging.info("Bron №%s → %s (%s)", bid, status, who)
    return b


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


# ═════════════ bosh menyu ═════════════

WELCOME = ("<b>Bravo — sauna va basseyn</b>\n\n"
           "Issiq sauna, salqin basseyn va sokinlik.\n"
           "Joyni bir daqiqada band qiling.")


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
    own = ASSETS / "welcome_photo.jpg"
    photo = FSInputFile(own) if own.exists() else cfg.WELCOME_PHOTO_URL
    try:
        await m.answer_photo(photo, caption=WELCOME, reply_markup=main_menu())
    except Exception:
        await m.answer(WELCOME, reply_markup=main_menu())


@router.message(Command("id"))
async def show_id(m: Message):
    await m.answer(f"Chat ID: <code>{m.chat.id}</code>\nSizning ID: <code>{m.from_user.id}</code>")


@router.message(F.text == BTN_PRICES)
async def prices(m: Message):
    parts = ["<b>Narxlar va vaqtlar</b>\n"]
    for k, r in cfg.ROOMS.items():
        parts.append(f"<b>{r['name']}</b>\n<i>{r['desc']}</i>\n{price_line(r)}\n{schedule_text(k)}\n")
    parts.append(f"Instagram sahifamizga obuna bo'lsangiz — <b>{cfg.INSTAGRAM_DISCOUNT}% chegirma</b>")
    await m.answer("\n".join(parts), reply_markup=ikb([[("Joy band qilish", "go_book")],
                                                        [("Instagram", cfg.INSTAGRAM_URL)]]))


@router.message(F.text == BTN_CONTACT)
async def contact(m: Message):
    if cfg.LOCATION:
        await m.answer_venue(latitude=cfg.LOCATION[0], longitude=cfg.LOCATION[1],
                             title=cfg.SAUNA_NAME, address=cfg.ADDRESS)
    hours = "\n".join(f"{r['name']}: {schedule_text(k)}" for k, r in cfg.ROOMS.items())
    await m.answer(f"<b>{cfg.SAUNA_NAME}</b>\n{LINE}\n{cfg.ADDRESS}\n{cfg.PHONE}\n\n{hours}",
                   reply_markup=ikb(map_buttons() + [[("Instagram", cfg.INSTAGRAM_URL)]]))


@router.message(F.text == BTN_MY)
async def my_bookings(m: Message):
    rows = db.user_bookings(m.from_user.id, now())
    if not rows:
        await m.answer("Hozircha faol broningiz yo'q.", reply_markup=ikb([[("Joy band qilish", "go_book")]]))
        return
    for b in rows:
        await m.answer(f"{card(b, for_admin=False)}\n{LINE}\n{db.STATUS_UZ.get(b['status'], b['status'])}",
                       reply_markup=ikb([[("Bronni bekor qilish", f"ucancel:{b['id']}")]]))


@router.callback_query(F.data.startswith("ucancel:"))
async def user_cancel(c: CallbackQuery, bot: Bot):
    b = db.get(int(c.data.split(":")[1]))
    if not b or b["user_id"] != c.from_user.id or b["status"] not in db.ACTIVE:
        await c.answer("Bu bronni bekor qilib bo'lmaydi", show_alert=True)
        return
    db.set_status(b["id"], "cancelled")
    b = db.get(b["id"])
    await c.message.edit_text(f"{card(b, for_admin=False)}\n{LINE}\nBekor qilindi")
    await notify_admins(bot, f"🚫 <b>Mijoz bronni bekor qildi №{b['id']}</b>\n\n{card(b)}")
    await c.answer("Bron bekor qilindi")


@router.callback_query(F.data.startswith("photos:"))
async def show_photos(c: CallbackQuery, bot: Bot):
    await c.answer()
    k = c.data.split(":")[1]
    files = room_photos(k)
    if files:
        media = [InputMediaPhoto(media=FSInputFile(p)) for p in files]
        media[0].caption = f"<b>{cfg.ROOMS[k]['name']}</b>"
        await bot.send_media_group(c.message.chat.id, media)


# ═════════════ chat orqali bron (Mini App ochilmasa zaxira yo'l) ═════════════

def step(n: int, title: str) -> str:
    return f"<i>{n}/{STEPS}</i>\n<b>{title}</b>"


@router.callback_query(F.data == "cancel")
async def cancel_flow(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.edit_text("Bron bekor qilindi.")
    await c.answer()


@router.message(F.text == BTN_BOOK)
@router.message(Command("bron"))
async def book_start(m: Message, state: FSMContext):
    await ask_gender(m, state)


@router.callback_query(F.data == "go_book")
async def book_start_cb(c: CallbackQuery, state: FSMContext):
    await ask_gender(c.message, state)
    await c.answer()


async def ask_gender(msg: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Booking.gender)
    await msg.answer(step(1, "Kim uchun band qilasiz?") +
                     "\n\nOddiy saunada erkaklar va ayollar vaqti alohida.",
                     reply_markup=ikb([[(v, f"g:{k}") for k, v in cfg.GENDERS.items()], CANCEL]))


@router.callback_query(Booking.gender, F.data.startswith("g:"))
async def pick_gender(c: CallbackQuery, state: FSMContext):
    g = c.data.split(":")[1]
    await state.update_data(gender=g)
    await state.set_state(Booking.room)
    text = step(2, "Qaysi joy?") + "\n"
    rows = []
    for k, r in cfg.ROOMS.items():
        text += f"\n<b>{r['name']}</b>\n{price_line(r)}\n<i>{schedule_text(k, g)}</i>\n"
        row = [(r["name"], f"room:{k}")]
        if room_photos(k):
            row.append(("Suratlar", f"photos:{k}"))
        rows.append(row)
    await c.message.edit_text(text, reply_markup=ikb(rows + [CANCEL]))
    await c.answer()


@router.callback_query(Booking.room, F.data.startswith("room:"))
async def pick_room(c: CallbackQuery, state: FSMContext):
    room = c.data.split(":")[1]
    await state.update_data(room=room)
    t = today0()
    days = []
    for i in range(cfg.DAYS_AHEAD):
        d = t + timedelta(days=i)
        days.append(("Bugun" if i == 0 else "Ertaga" if i == 1 else f"{WD_SHORT[d.weekday()]}, {d.day}",
                     f"day:{d:%Y-%m-%d}"))
    await state.set_state(Booking.day)
    data = await state.get_data()
    await c.message.edit_text(step(3, "Qaysi kuni?") + f"\n\n{cfg.ROOMS[room]['name']}\n<i>{schedule_text(room, data['gender'])}</i>",
                              reply_markup=ikb(chunk(days, 3) + [CANCEL]))
    await c.answer()


@router.callback_query(Booking.day, F.data.startswith("day:"))
async def pick_day(c: CallbackQuery, state: FSMContext):
    day = datetime.strptime(c.data.split(":")[1], "%Y-%m-%d")
    data = await state.get_data()
    slots = day_slots(data["room"], data["gender"], day)
    if not slots:
        await c.answer("Bu kunda bo'sh vaqt yo'q. Boshqa kunni tanlang", show_alert=True)
        return
    await state.update_data(day=day.isoformat())
    await state.set_state(Booking.time)
    btns = [(fmt_min(s), f"t:{s}") for s, _ in slots]
    await c.message.edit_text(step(4, "Soat nechada?") + f"\n\n{nice_date(day)}\n<i>Faqat bo'sh vaqtlar ko'rsatilgan</i>",
                              reply_markup=ikb(chunk(btns, 4) + [CANCEL]))
    await c.answer()


@router.callback_query(Booking.time, F.data.startswith("t:"))
async def pick_time(c: CallbackQuery, state: FSMContext):
    s = int(c.data.split(":")[1])
    data = await state.get_data()
    day = datetime.fromisoformat(data["day"])
    durs = dict(day_slots(data["room"], data["gender"], day)).get(s)
    if not durs:
        await c.answer("Bu vaqt hozirgina band bo'ldi, boshqasini tanlang", show_alert=True)
        return
    await state.update_data(start_min=s)
    r = cfg.ROOMS[data["room"]]
    who = "1 kishi" if r["pricing"] == "per_person" else "butun zal"
    await state.set_state(Booking.duration)
    await c.message.edit_text(step(5, "Qancha vaqt?") + f"\n\n{fmt_min(s)} dan",
                              reply_markup=ikb([[(f"{d} soat · {money(r['price_2h'] * d // 2)} ({who})", f"dur:{d}")]
                                                for d in durs] + [CANCEL]))
    await c.answer()


@router.callback_query(Booking.duration, F.data.startswith("dur:"))
async def pick_duration(c: CallbackQuery, state: FSMContext):
    hours = int(c.data.split(":")[1])
    await state.update_data(duration=hours)
    data = await state.get_data()
    r = cfg.ROOMS[data["room"]]
    await state.set_state(Booking.people)
    if r["pricing"] == "per_person":
        btns = [(f"{n} kishi · {money(price_for(data['room'], hours, n)[1])}", f"ppl:{n}") for n in range(1, r["capacity"] + 1)]
        kb = chunk(btns, 2)
    else:
        kb = chunk([(str(n), f"ppl:{n}") for n in range(1, r["capacity"] + 1)], 5)
    await c.message.edit_text(step(6, "Necha kishi?"), reply_markup=ikb(kb + [CANCEL]))
    await c.answer()


@router.callback_query(Booking.people, F.data.startswith("ppl:"))
async def pick_people(c: CallbackQuery, state: FSMContext):
    await state.update_data(people=int(c.data.split(":")[1]))
    await state.set_state(Booking.insta)
    await c.message.edit_text(
        step(7, f"Instagram chegirmasi −{cfg.INSTAGRAM_DISCOUNT}%") +
        "\n\nSahifamizga obuna bo'lsangiz, butun bronga chegirma beramiz.",
        reply_markup=ikb([[("Sahifani ochish", cfg.INSTAGRAM_URL)], [("Obuna bo'ldim", "insta:yes")],
                          [("Chegirmasiz davom etish", "insta:no")]]))
    await c.answer()


@router.callback_query(Booking.insta, F.data.startswith("insta:"))
async def pick_insta(c: CallbackQuery, state: FSMContext):
    if c.data == "insta:yes":
        await state.set_state(Booking.insta_name)
        await c.message.edit_text("Instagram username'ingizni yozing (masalan: @aziza_007).\n"
                                  "Kelganingizda administrator obunani tekshiradi.")
    else:
        await state.update_data(instagram=None)
        await state.set_state(Booking.name)
        await c.message.edit_text(step(8, "Ismingiz?"))
    await c.answer()


@router.message(Booking.insta_name, F.text)
async def get_insta(m: Message, state: FSMContext):
    h = m.text.strip().split()[0][:40]
    await state.update_data(instagram=h if h.startswith("@") else "@" + h)
    await state.set_state(Booking.name)
    await m.answer(step(8, "Ismingiz?"))


@router.message(Booking.name, F.text)
async def get_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip()[:60])
    await state.set_state(Booking.phone)
    await m.answer("Telefon raqamingiz? Tugmani bosing yoki yozing: +998 90 123 45 67",
                   reply_markup=ReplyKeyboardMarkup(
                       keyboard=[[KeyboardButton(text="Raqamimni yuborish", request_contact=True)]],
                       resize_keyboard=True, one_time_keyboard=True))


@router.message(Booking.phone, F.contact | F.text)
async def get_phone(m: Message, state: FSMContext):
    digits = "".join(ch for ch in (m.contact.phone_number if m.contact else m.text) if ch.isdigit())
    if len(digits) == 9:
        digits = "998" + digits
    if len(digits) < 12:
        await m.answer("Raqam to'liq emas. Masalan: +998 90 123 45 67")
        return
    await state.update_data(phone="+" + digits)
    d = await state.get_data()
    start = datetime.fromisoformat(d["day"]) + timedelta(minutes=d["start_min"])
    end = start + timedelta(hours=d["duration"])
    disc = cfg.INSTAGRAM_DISCOUNT if d.get("instagram") else 0
    r = cfg.ROOMS[d["room"]]
    await state.set_state(Booking.confirm)
    await m.answer("Tekshiring:", reply_markup=ReplyKeyboardRemove())
    await m.answer(
        f"<b>{r['name']}</b>\n{LINE}\nSana: {nice_date(start)}\nVaqt: {start:%H:%M} – {end:%H:%M}\n"
        f"Mehmonlar: {d['people']} kishi\n" + ("" if is_mixed(d["room"]) else f"Seans: {cfg.GENDERS[d['gender']]} vaqti\n")
        + f"{LINE}\n{breakdown(d['room'], d['duration'], d['people'], disc)}\n{LINE}\n{escape(d['name'])} · {d['phone']}",
        reply_markup=ikb([[("Tasdiqlayman", "confirm")], CANCEL]))


@router.callback_query(Booking.confirm, F.data == "confirm")
async def confirm(c: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    await state.clear()
    start = datetime.fromisoformat(d["day"]) + timedelta(minutes=d["start_min"])
    b = await create_booking(bot, user_id=c.from_user.id, username=c.from_user.username, name=d["name"],
                             phone=d["phone"], room=d["room"], gender=d["gender"], start=start,
                             hours=d["duration"], people=d["people"], instagram=d.get("instagram"))
    if not b:
        await c.message.edit_text("Afsuski, bu vaqtni hozirgina boshqa mehmon band qildi. Boshqa vaqtni tanlang.")
    else:
        await c.message.edit_text(f"<b>Rahmat, {escape(d['name'])}!</b>\nBron №{b['id']} qabul qilindi. "
                                  f"Administrator tasdiqlagach xabar beramiz.\n\n{card(b, for_admin=False)}")
    await c.message.answer("Menyu", reply_markup=main_menu())
    await c.answer()


# ═════════════ adminlar ═════════════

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
        "/hafta — 7 kunlik\n/export — barcha bronlar (Excel)\n/adminlar — adminlar ro'yxati"
        + ("" if owner else "\n/chiqish — adminlikdan chiqish"),
        reply_markup=ikb([[("Barcha bronlarni ochish", "go_admin")]]
                         + ([[("Admin qo'shish", "adm_invite")], [("Adminlarni boshqarish", "adm_list")]] if owner else [])))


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
        await c.message.edit_reply_markup(reply_markup=ikb([[("Barcha bronlar", "go_admin")]]))
        return
    await c.message.edit_text(f"{db.STATUS_UZ[status]} №{b['id']} · {escape(c.from_user.full_name)}\n\n{card(b)}",
                              reply_markup=ikb([[("Barcha bronlar", "go_admin")]]))
    await c.answer("Saqlandi")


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
        await m.answer(f"№{b['id']} · {db.STATUS_UZ.get(b['status'])}\n\n{card(b)}")


@router.message(Command("bugun"))
async def cmd_today(m: Message):
    await send_list(m, today0(), today0() + timedelta(days=1), "Bugungi bronlar")


@router.message(Command("ertaga"))
async def cmd_tomorrow(m: Message):
    t = today0() + timedelta(days=1)
    await send_list(m, t, t + timedelta(days=1), "Ertangi bronlar")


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
                "Ism", "Telefon", "Instagram", "Telegram", "Baho", "Fikr", "Yaratilgan"])
    for b in db.all_rows():
        w.writerow([b["id"], db.STATUS_UZ.get(b["status"], b["status"]),
                    cfg.ROOMS.get(b["room"], {}).get("name", b["room"]), cfg.GENDERS.get(b["gender"] or "", ""),
                    b["start"], b["end"], b["people"], b["price"], b["discount"] or 0, b["name"], b["phone"],
                    b["instagram"] or "", b["username"] or "", b["rating"] or "", b["feedback"] or "", b["created"]])
    await m.answer_document(BufferedInputFile(buf.getvalue().encode("utf-8-sig"), filename=f"bronlar_{now():%Y%m%d}.csv"))


# ═════════════ eslatma va baho ═════════════

async def scheduler(bot: Bot):
    """Har daqiqada: 2 soat oldin eslatma, tashrifdan 1 soat keyin baho so'rash."""
    while True:
        try:
            for b in db.due_reminders(now(), timedelta(hours=cfg.REMIND_BEFORE_HOURS)):
                db.set_field(b["id"], "reminded", 1)
                start = datetime.fromisoformat(b["start"])
                when = "Bugun" if start.date() == now().date() else "Ertaga"
                try:
                    await bot.send_message(
                        b["user_id"],
                        f"<b>{when} soat {start:%H:%M} da sizni kutamiz.</b>\n\n"
                        f"{cfg.ROOMS.get(b['room'], {}).get('name', '')} · {b['people']} kishi\n"
                        f"Kechikib qolsangiz, oldindan xabar bering: {cfg.PHONE}",
                        reply_markup=ikb(map_buttons()) if cfg.LOCATION else None)
                except Exception:
                    logging.exception("Eslatma yuborilmadi")
            for b in db.due_reviews(now(), timedelta(hours=1)):
                db.set_field(b["id"], "asked_review", 1)
                try:
                    await bot.send_message(
                        b["user_id"], f"<b>{escape(b['name'])}, dam olish qanday o'tdi?</b>\nBahoyingizni tanlang:",
                        reply_markup=ikb([[("⭐" * n, f"rate:{b['id']}:{n}")] for n in range(5, 0, -1)]))
                except Exception:
                    logging.exception("Baho so'rovi yuborilmadi")
        except Exception:
            logging.exception("Scheduler xatosi")
        await asyncio.sleep(60)


@router.callback_query(F.data.startswith("rate:"))
async def rate(c: CallbackQuery, state: FSMContext, bot: Bot):
    _, bid, n = c.data.split(":")
    b = db.get(int(bid))
    if not b or b["user_id"] != c.from_user.id:
        await c.answer()
        return
    n = int(n)
    db.set_field(b["id"], "rating", n)
    await notify_admins(bot, f"{'⭐' * n} baho · №{b['id']} · {escape(b['name'])} ({escape(b['phone'])})")
    if n >= 4:
        await c.message.edit_text(f"{'⭐' * n}\n\n<b>Rahmat!</b> Sizni yana kutamiz.\n"
                                  "Taassurotingizni Instagram'da bo'lishsangiz, biz uchun katta yordam bo'ladi.",
                                  reply_markup=ikb([[("Instagram", cfg.INSTAGRAM_URL)], [("Yana band qilish", "go_book")]]))
    else:
        await state.set_state(Feedback.text)
        await state.update_data(fb_id=b["id"])
        await c.message.edit_text(f"{'⭐' * n}\n\nRahmat. <b>Nima yoqmadi?</b> Bir-ikki so'z yozing — tuzatamiz.")
    await c.answer()


@router.message(Feedback.text, F.text)
async def feedback_text(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    b = db.get(data["fb_id"])
    db.set_field(b["id"], "feedback", m.text[:1000])
    await notify_admins(bot, f"💬 <b>Mijoz fikri</b> · №{b['id']} · {escape(b['name'])} ({escape(b['phone'])})\n"
                             f"{'⭐' * (b['rating'] or 0)}\n\n{escape(m.text[:1000])}")
    await m.answer("Rahmat! Fikringiz rahbariyatga yetkazildi.", reply_markup=main_menu())


# ═════════════ Mini App serveri ═════════════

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


def booking_json(b) -> dict:
    s, e = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
    return {
        "id": b["id"], "status": b["status"], "room": cfg.ROOMS.get(b["room"], {}).get("name", b["room"]),
        "gender": cfg.GENDERS.get(b["gender"] or "", ""), "date": f"{s:%Y-%m-%d}", "date_text": nice_date(s),
        "time": f"{s:%H:%M} – {e:%H:%M}", "people": b["people"], "price": b["price"], "discount": b["discount"] or 0,
        "name": b["name"], "phone": b["phone"], "username": b["username"], "instagram": b["instagram"],
    }


def make_web_app(bot: Bot) -> web.Application:
    app = web.Application()

    def err(t, code=400):
        return web.json_response({"error": t}, status=code)

    async def body_user(req):
        try:
            d = await req.json()
        except Exception:
            return None, None
        return d, check_init_data(d.get("initData", ""))

    async def index(_):
        return web.FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    async def api_config(_):
        rooms = {}
        for k, r in cfg.ROOMS.items():
            photos = room_photos(k)
            sched = {g: window(k, g) for g in (["all"] if is_mixed(k) else list(r["schedule"]))}
            rooms[k] = {"name": r["name"], "desc": r["desc"], "pricing": r["pricing"], "price_2h": r["price_2h"],
                        "capacity": r["capacity"], "schedule": sched, "mixed": is_mixed(k),
                        "photo": f"photos/{k}/{photos[0].name}" if photos else None}
        return web.json_response({
            "rooms": rooms, "genders": cfg.GENDERS, "today": f"{today0():%Y-%m-%d}", "days_ahead": cfg.DAYS_AHEAD,
            "step": cfg.SLOT_STEP_MIN, "durations": cfg.DURATIONS, "discount": cfg.INSTAGRAM_DISCOUNT,
            "instagram": cfg.INSTAGRAM_URL, "phone": cfg.PHONE,
        })

    async def api_slots(req):
        room, gender, date = req.query.get("room"), req.query.get("gender"), req.query.get("date", "")
        if room not in cfg.ROOMS or gender not in cfg.GENDERS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            return err("Noto'g'ri so'rov")
        day = datetime.strptime(date, "%Y-%m-%d")
        return web.json_response({"slots": [{"start": s, "durations": d} for s, d in day_slots(room, gender, day)]})

    async def api_book(req):
        d, user = await body_user(req)
        if d is None:
            return err("Noto'g'ri so'rov")
        if not user:
            return err("Iltimos, sahifani Telegram ichida, bot orqali oching", 403)
        room, gender = d.get("room"), d.get("gender")
        if room not in cfg.ROOMS or gender not in cfg.GENDERS:
            return err("Joy yoki seans tanlanmagan")
        r = cfg.ROOMS[room]
        try:
            day = datetime.strptime(str(d.get("date")), "%Y-%m-%d")
            start_min, hours, people = int(d["start"]), int(d["hours"]), int(d["people"])
        except Exception:
            return err("Ma'lumotlar to'liq emas")
        if not 0 <= (day - today0()).days < cfg.DAYS_AHEAD or not 1 <= people <= r["capacity"]:
            return err("Tanlov noto'g'ri")
        # Vaqt shu jins oynasida va hozir bo'shmi — server o'zi qayta hisoblaydi
        if hours not in dict(day_slots(room, gender, day)).get(start_min, []):
            return err("Bu vaqt band yoki sizning seansingizga to'g'ri kelmaydi. Boshqa vaqtni tanlang", 409)
        name = str(d.get("name", "")).strip()[:60]
        digits = "".join(ch for ch in str(d.get("phone", "")) if ch.isdigit())
        if not name or len(digits) < 12:
            return err("Ism va telefon raqamini to'liq yozing")
        insta = (str(d.get("instagram") or "").strip().split() or [""])[0][:40] or None
        if insta and not insta.startswith("@"):
            insta = "@" + insta
        start = day + timedelta(minutes=start_min)
        b = await create_booking(bot, user_id=user["id"], username=user.get("username"), name=name,
                                 phone="+" + digits, room=room, gender=gender, start=start, hours=hours,
                                 people=people, instagram=insta)
        if not b:
            return err("Bu vaqtni hozirgina boshqa mehmon band qildi. Boshqa vaqtni tanlang", 409)
        try:
            await bot.send_message(user["id"], f"<b>Rahmat, {escape(name)}!</b>\nBron №{b['id']} qabul qilindi. "
                                               f"Administrator tasdiqlagach xabar beramiz.\n\n{card(b, for_admin=False)}",
                                   reply_markup=main_menu())
        except Exception:
            logging.exception("Mijozga tasdiq xabari yuborilmadi")
        return web.json_response({"booking": booking_json(b)})

    async def api_me(req):
        _, user = await body_user(req)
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

    async def owner_only(req):
        d, user = await body_user(req)
        return (d, user) if user and is_owner(user["id"]) else (None, None)

    async def api_admins(req):
        d, user = await owner_only(req)
        if not user:
            return err("Faqat asosiy admin uchun", 403)
        return web.json_response({"admins": [{"id": r["user_id"], "name": r["name"], "owner": r["role"] == "owner"}
                                             for r in db.admins_list()]})

    async def api_invite(req):
        d, user = await owner_only(req)
        if not user:
            return err("Faqat asosiy admin uchun", 403)
        return web.json_response({"link": new_invite_link(user["id"]), "hours": cfg.INVITE_HOURS})

    async def api_remove(req):
        d, user = await owner_only(req)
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

    async def api_admin_list(req):
        _, user = await body_user(req)
        if not user or not is_admin(user["id"]):
            return err("Ruxsat yo'q", 403)
        return web.json_response({"bookings": [booking_json(b) for b in db.upcoming(now())]})

    async def api_admin_decide(req):
        d, user = await body_user(req)
        if not user or not is_admin(user["id"]):
            return err("Ruxsat yo'q", 403)
        status = {"ok": "confirmed", "no": "rejected"}.get(d.get("action"))
        if not status:
            return err("Noto'g'ri amal")
        b = await apply_decision(bot, int(d.get("id", 0)), status, user.get("first_name", "admin"))
        if not b:
            return err("Bu bron allaqachon ko'rib chiqilgan", 409)
        return web.json_response({"booking": booking_json(b)})

    app.router.add_get("/", index)
    app.router.add_get("/api/config", api_config)
    app.router.add_get("/api/slots", api_slots)
    app.router.add_post("/api/book", api_book)
    app.router.add_post("/api/me", api_me)
    app.router.add_post("/api/admin/login", api_admin_login)
    app.router.add_post("/api/admin/list", api_admin_list)
    app.router.add_post("/api/admin/decide", api_admin_decide)
    app.router.add_post("/api/admin/admins", api_admins)
    app.router.add_post("/api/admin/invite", api_invite)
    app.router.add_post("/api/admin/remove", api_remove)
    PHOTOS.mkdir(parents=True, exist_ok=True)
    app.router.add_static("/photos/", PHOTOS, show_index=False)
    return app


async def start_tunnel() -> str:
    """tools/cloudflared.exe bo'lsa, vaqtinchalik https manzil ochadi."""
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


async def main():
    global WEBAPP_URL, BOT_USERNAME
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db.init()
    logging.info("Baza: %s", "Postgres (doimiy)" if db.PG else f"SQLite fayl {db.DB_PATH}")
    if os.getenv("RENDER") and not db.PG:
        logging.warning("DIQQAT: DATABASE_URL yo'q — Render'da bronlar qayta ishga tushganda o'chib ketadi!")
    bot = Bot(cfg.BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    BOT_USERNAME = (await bot.me()).username
    dp = Dispatcher()
    dp.include_router(router)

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
    WEBAPP_URL = public or await start_tunnel()
    if WEBAPP_URL:
        logging.info("Mini App manzili: %s", WEBAPP_URL)
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Bron", web_app=WebAppInfo(url=WEBAPP_URL)))
    else:
        logging.warning("Mini App uchun https manzil yo'q — chat orqali bron ishlaydi")

    await bot.set_my_commands([BotCommand(command="start", description="Bosh menyu"),
                               BotCommand(command="bron", description="Joy band qilish")])
    await bot.set_my_description("Bravo — sauna va basseyn. Bir daqiqada joy band qiling. "
                                 f"Instagram obunachilariga {cfg.INSTAGRAM_DISCOUNT}% chegirma.")
    await bot.set_my_short_description("Bravo — sauna va basseyn. Joy band qilish.")
    asyncio.create_task(scheduler(bot))

    if public:
        await bot.set_webhook(public + "/tg/webhook", secret_token=hook_secret,
                              allowed_updates=dp.resolve_used_update_types())
        logging.info("Webhook rejimi: %s/tg/webhook", public)
        if os.getenv("RENDER_EXTERNAL_URL"):
            asyncio.create_task(keep_awake(public))
        await asyncio.Event().wait()  # abadiy ishlaydi
    else:
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
