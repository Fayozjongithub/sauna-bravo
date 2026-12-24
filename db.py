"""Bronlar bazasi: kompyuterda SQLite fayl, serverda Postgres (Neon, bepul).

DATA_DIR berilsa — o'sha papkadagi (Render'da doimiy disk) bookings.db;
aks holda DATABASE_URL (postgresql://...) bo'lsa — Postgres, bo'lmasa bot papkasidagi bookings.db.
Barcha so'rovlar ikkala bazada bir xil ishlaydi.
"""
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "")
# DATA_DIR (doimiy disk) berilsa — SQLite ustun turadi, DATABASE_URL e'tiborga olinmaydi
PG = not os.getenv("DATA_DIR") and DATABASE_URL.startswith(("postgres://", "postgresql://"))
DB_PATH = (Path(os.environ["DATA_DIR"]) / "bookings.db") if os.getenv("DATA_DIR") else Path(__file__).with_name("bookings.db")

ACTIVE = ("pending", "confirmed")
STATUS_UZ = {
    "pending": "⏳ Kutilmoqda",
    "confirmed": "✅ Tasdiqlangan",
    "rejected": "❌ Rad etilgan",
    "cancelled": "🚫 Bekor qilingan",
}
BOOKING_COLS = ("user_id, username, name, phone, room, start, \"end\", people, price, status, created, "
                "instagram, discount, gender, insta_status, lang, source")


class Row(dict):
    """Ustunga ham nomi (r['name']), ham tartib raqami (r[0]) bilan murojaat."""
    def __init__(self, names, values):
        super().__init__(zip(names, values))
        self._v = tuple(values)

    def __getitem__(self, k):
        return self._v[k] if isinstance(k, int) else super().__getitem__(k)

    def keys(self):
        return super().keys()


# ───────────── ulanish ─────────────
_pool = None
_lock = threading.Lock()


def _pg_pool():
    global _pool
    with _lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool
            # min_size=0: bo'sh turganda ulanish yopiladi — Neon uxlaydi va bepul soatlar sarflanmaydi
            _pool = ConnectionPool(DATABASE_URL, min_size=0, max_size=4, max_idle=120, kwargs={"autocommit": True},
                                   check=ConnectionPool.check_connection, open=True)
    return _pool


def _sql(q: str) -> str:
    return q.replace("?", "%s") if PG else q


class _Conn:
    """Kichik o'ram: ? belgilarini moslaydi va Row qaytaradi."""
    def __init__(self, raw):
        self.raw = raw
        self.wrote = False

    def run(self, q, args=()):
        if q.lstrip().startswith(("INSERT INTO bookings", "UPDATE bookings")):
            self.wrote = True
        cur = self.raw.cursor()
        cur.execute(_sql(q), tuple(args))
        return cur

    def rows(self, q, args=()):
        cur = self.run(q, args)
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [Row(names, r) for r in cur.fetchall()]

    def one(self, q, args=()):
        r = self.rows(q, args)
        return r[0] if r else None

    def count(self, q, args=()) -> int:
        return self.run(q, args).rowcount


# Bronlar o'zgarganda qo'yiladi: eslatmalar jadvali bazani har daqiqada emas, faqat kerak bo'lganda o'qiydi
bookings_changed = threading.Event()


@contextmanager
def conn(tx=False):
    """tx=True — bitta tranzaksiya (yozish qulfi bilan)."""
    with _conn(tx) as c:
        yield c
    if c.wrote:
        bookings_changed.set()  # saqlangandan keyin


@contextmanager
def _conn(tx=False):
    if PG:
        with _pg_pool().connection() as raw:
            if tx:
                with raw.transaction():
                    yield _Conn(raw)
            else:
                yield _Conn(raw)
    else:
        raw = sqlite3.connect(DB_PATH, isolation_level=None, timeout=15)
        try:
            if tx:
                raw.execute("BEGIN IMMEDIATE")  # SQLite: butun bazani yozish uchun qulflaydi
            yield _Conn(raw)
            if tx:
                raw.execute("COMMIT")
        except Exception:
            if tx:
                raw.execute("ROLLBACK")
            raise
        finally:
            raw.close()


def _lock_room(c: _Conn, room: str):
    """Postgres: shu xona uchun tranzaksiya qulfi (bir vaqtda faqat bitta bron yoziladi)."""
    if PG:
        c.run("SELECT pg_advisory_xact_lock(hashtext(?))", (room,))


# ───────────── jadvallar ─────────────
def init():
    if not PG:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    idcol = "BIGSERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with conn() as c:
        c.run(f"""CREATE TABLE IF NOT EXISTS bookings (
                id {idcol},
                user_id BIGINT NOT NULL, username TEXT, name TEXT NOT NULL, phone TEXT NOT NULL,
                room TEXT NOT NULL, start TEXT NOT NULL, "end" TEXT NOT NULL,
                people INTEGER NOT NULL, price INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', created TEXT NOT NULL)""")
        extra = [("instagram", "TEXT"), ("discount", "INTEGER DEFAULT 0"), ("reminded", "INTEGER DEFAULT 0"),
                 ("asked_review", "INTEGER DEFAULT 0"), ("rating", "INTEGER"), ("feedback", "TEXT"), ("gender", "TEXT"),
                 ("insta_status", "TEXT"), ("lang", "TEXT"), ("source", "TEXT")]
        if PG:
            for col, ddl in extra:
                c.run(f"ALTER TABLE bookings ADD COLUMN IF NOT EXISTS {col} {ddl}")
        else:
            have = {r[1] for r in c.rows("PRAGMA table_info(bookings)")}
            for col, ddl in extra:
                if col not in have:
                    c.run(f"ALTER TABLE bookings ADD COLUMN {col} {ddl}")
        c.run("CREATE INDEX IF NOT EXISTS bookings_room_start ON bookings (room, start)")
        c.run("CREATE TABLE IF NOT EXISTS admins (user_id BIGINT PRIMARY KEY, name TEXT, role TEXT NOT NULL DEFAULT 'admin')")
        if not PG and "role" not in {r[1] for r in c.rows("PRAGMA table_info(admins)")}:
            c.run("ALTER TABLE admins ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'")
        c.run("CREATE TABLE IF NOT EXISTS invites (token TEXT PRIMARY KEY, created_by BIGINT, created TEXT, used_by BIGINT)")
        c.run("CREATE TABLE IF NOT EXISTS users (user_id BIGINT PRIMARY KEY, lang TEXT)")
        ucols = [("name", "TEXT"), ("username", "TEXT"), ("first_seen", "TEXT"), ("last_seen", "TEXT"),
                 ("blocked", "INTEGER DEFAULT 0")]
        if PG:
            for col, ddl in ucols:
                c.run(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col} {ddl}")
        else:
            have_u = {r[1] for r in c.rows("PRAGMA table_info(users)")}
            for col, ddl in ucols:
                if col not in have_u:
                    c.run(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
        # Avval bron qilgan, lekin ro'yxatda yo'q mijozlarni ham qo'shib qo'yamiz
        c.run("INSERT INTO users (user_id, name, first_seen, last_seen, blocked) "
              "SELECT user_id, MAX(name), MIN(created), MAX(created), 0 FROM bookings WHERE user_id<>0 GROUP BY user_id "
              "ON CONFLICT(user_id) DO NOTHING")
        # Instagram: bitta username — bitta mijoz; status: claimed (da'vo) / verified / rejected
        c.run("CREATE TABLE IF NOT EXISTS insta (handle TEXT PRIMARY KEY, user_id BIGINT, status TEXT)")
        if PG:
            c.run("ALTER TABLE insta ADD COLUMN IF NOT EXISTS checked TEXT")
        elif "checked" not in {r[1] for r in c.rows("PRAGMA table_info(insta)")}:
            c.run("ALTER TABLE insta ADD COLUMN checked TEXT")


# ───────────── til ─────────────
def get_lang(user_id: int) -> str | None:
    with conn() as c:
        r = c.one("SELECT lang FROM users WHERE user_id=?", (user_id,))
    return r[0] if r else None


def touch_user(user_id: int, name: str, username: str | None, when: datetime):
    """Botga yozgan / sahifani ochgan har bir odamni yozib boradi (obunachilar soni uchun)."""
    ts = when.isoformat(timespec="seconds")
    with conn() as c:
        c.run("INSERT INTO users (user_id, name, username, first_seen, last_seen, blocked) VALUES (?, ?, ?, ?, ?, 0) "
              "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, username=excluded.username, "
              "last_seen=excluded.last_seen, blocked=0, "
              "first_seen=COALESCE(users.first_seen, excluded.first_seen)",
              (user_id, name, username, ts, ts))


def mark_blocked(user_id: int):
    with conn() as c:
        c.run("UPDATE users SET blocked=1 WHERE user_id=?", (user_id,))


def stats(now: datetime) -> dict:
    """Obunachilar va bronlar statistikasi."""
    iso = lambda d: d.isoformat(timespec="seconds")
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = today.replace(day=1)
    with conn() as c:
        one = lambda q, a=(): c.one(q, a)[0] or 0
        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "active": one("SELECT COUNT(*) FROM users WHERE blocked=0"),
            "blocked": one("SELECT COUNT(*) FROM users WHERE blocked=1"),
            "new_today": one("SELECT COUNT(*) FROM users WHERE first_seen >= ?", (iso(today),)),
            "new_week": one("SELECT COUNT(*) FROM users WHERE first_seen >= ?", (iso(today - timedelta(days=7)),)),
            "new_month": one("SELECT COUNT(*) FROM users WHERE first_seen >= ?", (iso(month),)),
            "seen_week": one("SELECT COUNT(*) FROM users WHERE last_seen >= ?", (iso(today - timedelta(days=7)),)),
            "lang": {r[0] or "?": r[1] for r in c.rows("SELECT lang, COUNT(*) FROM users GROUP BY lang")},
            "clients": one("SELECT COUNT(DISTINCT user_id) FROM bookings WHERE user_id<>0 AND status IN (?,?)", ACTIVE),
            "bk_month": one("SELECT COUNT(*) FROM bookings WHERE COALESCE(source,'')<>'block' AND status IN (?,?) AND start >= ?",
                            (*ACTIVE, iso(month))),
            "bk_pending": one("SELECT COUNT(*) FROM bookings WHERE status='pending' AND \"end\" > ?", (iso(now),)),
            "rev_month": one("SELECT SUM(price) FROM bookings WHERE status='confirmed' AND start >= ? AND start < ?",
                             (iso(month), iso((month + timedelta(days=32)).replace(day=1)))),
            "rating": (lambda r: (float(r[0]) if r[0] is not None else None, r[1] or 0))(
                c.one("SELECT AVG(rating), COUNT(rating) FROM bookings WHERE rating IS NOT NULL")),
        }


def set_lang(user_id: int, lang: str):
    with conn() as c:
        c.run("INSERT INTO users (user_id, lang) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang",
              (user_id, lang))


# ───────────── Instagram chegirmasi ─────────────
def claim_handle(handle: str, user_id: int, recheck_before: datetime | None = None) -> str:
    """Username'ni mijozga bog'laydi. Qaytaradi: 'verified' | 'claimed' | 'rejected' | 'taken' (boshqa mijozniki).

    Obunadan chiqib ketishga qarshi: 'verified' faqat recheck_before'dan keyin tekshirilgan bo'lsa amal qiladi,
    eskirgan bo'lsa yana 'claimed' (qayta tekshirish kerak) bo'ladi.
    """
    with conn(tx=True) as c:
        _lock_room(c, "__insta__")
        r = c.one("SELECT user_id, status, checked FROM insta WHERE handle=?", (handle,))
        if r is None:
            c.run("INSERT INTO insta (handle, user_id, status) VALUES (?, ?, 'claimed')", (handle, user_id))
            return "claimed"
        if r[0] != user_id:
            return "taken"
        if r[1] == "verified" and recheck_before and (not r[2] or r[2] < recheck_before.isoformat(timespec="seconds")):
            c.run("UPDATE insta SET status='claimed' WHERE handle=?", (handle,))
            return "claimed"
        return r[1]


def set_handle_status(handle: str, status: str, checked: datetime | None = None):
    with conn() as c:
        if checked:
            c.run("UPDATE insta SET status=?, checked=? WHERE handle=?",
                  (status, checked.isoformat(timespec="seconds"), handle))
        else:
            c.run("UPDATE insta SET status=? WHERE handle=?", (status, handle))


def set_insta_result(booking_id: int, status: str, price: int | None = None, discount: int | None = None):
    with conn() as c:
        if price is None:
            c.run("UPDATE bookings SET insta_status=? WHERE id=?", (status, booking_id))
        else:
            c.run("UPDATE bookings SET insta_status=?, price=?, discount=? WHERE id=?",
                  (status, price, discount, booking_id))


# ───────────── adminlar ─────────────
def add_admin(user_id: int, name: str, role: str = "admin"):
    with conn() as c:
        c.run("INSERT INTO admins (user_id, name, role) VALUES (?, ?, ?) "
              "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, "
              "role=CASE WHEN admins.role='owner' THEN 'owner' ELSE excluded.role END",
              (user_id, name, role))


def claim_owner(user_id: int, name: str) -> bool:
    """Asosiy admin hali yo'q bo'lsa — shu odam asosiy admin bo'ladi (atomar)."""
    with conn(tx=True) as c:
        _lock_room(c, "__owner__")
        if c.one("SELECT COUNT(*) FROM admins WHERE role='owner'")[0]:
            return False
        c.run("INSERT INTO admins (user_id, name, role) VALUES (?, ?, 'owner') "
              "ON CONFLICT(user_id) DO UPDATE SET role='owner', name=excluded.name", (user_id, name))
        return True


def owner_ids() -> list[int]:
    with conn() as c:
        return [r[0] for r in c.rows("SELECT user_id FROM admins WHERE role='owner'")]


def admin_ids() -> list[int]:
    with conn() as c:
        return [r[0] for r in c.rows("SELECT user_id FROM admins")]


def admins_list():
    with conn() as c:
        return c.rows("SELECT user_id, name, role FROM admins ORDER BY role DESC, name")


def remove_admin(user_id: int) -> bool:
    """Oddiy adminni o'chiradi. Asosiy adminni o'chirib bo'lmaydi."""
    with conn() as c:
        return c.count("DELETE FROM admins WHERE user_id=? AND role<>'owner'", (user_id,)) == 1


def create_invite(token: str, created_by: int, created: datetime):
    with conn() as c:
        c.run("INSERT INTO invites (token, created_by, created) VALUES (?, ?, ?)",
              (token, created_by, created.isoformat(timespec="seconds")))


def use_invite(token: str, user_id: int, not_before: datetime):
    """Bir martalik taklif: ishlatilmagan va muddati o'tmagan bo'lsa — kim yaratganini qaytaradi."""
    with conn(tx=True) as c:
        row = c.one("SELECT created_by FROM invites WHERE token=? AND used_by IS NULL AND created >= ?",
                    (token, not_before.isoformat(timespec="seconds")))
        if not row or c.count("UPDATE invites SET used_by=? WHERE token=? AND used_by IS NULL", (user_id, token)) != 1:
            return None
        return row[0]


# ───────────── bronlar ─────────────
def _shift(iso: str, minutes: int) -> str:
    return (datetime.fromisoformat(iso) + timedelta(minutes=minutes)).isoformat(timespec="minutes")


def _clash(c: _Conn, room: str, start: str, end: str, gap: int = 0, skip: int = 0) -> int:
    """Kesishadigan faol yozuvlar soni. gap — bronlar orasidagi tanaffus (yopilgan vaqtga qo'llanmaydi)."""
    return c.one("SELECT COUNT(*) FROM bookings WHERE room=? AND id<>? AND status IN (?,?) AND "
                 "((start < ? AND \"end\" > ?) OR (COALESCE(source,'')<>'block' AND start < ? AND \"end\" > ?))",
                 (room, skip, *ACTIVE, end, start, _shift(end, gap), _shift(start, -gap)))[0]


def add_if_free(gap: int = 0, **b) -> int | None:
    """Band qilish ALGORITMI: tekshirish va yozish bitta qulflangan tranzaksiyada.

    Ikki kishi bir vaqtda bossa ham faqat birinchisi o'tadi, ikkinchisi None oladi (vaqt band).
    Ikki oraliq [a1,a2) va [b1,b2) kesishadi, agar a1 < b2 va b1 < a2 bo'lsa.
    """
    for k in ("gender", "insta_status", "lang", "source", "instagram"):
        b.setdefault(k, None)
    b.setdefault("discount", 0)
    b.setdefault("status", "pending")   # admin qo'shgani / yopilgan vaqt — darhol 'confirmed'
    with conn(tx=True) as c:
        _lock_room(c, b["room"])
        if _clash(c, b["room"], b["start"], b["end"], gap):
            return None
        vals = (b["user_id"], b["username"], b["name"], b["phone"], b["room"], b["start"], b["end"], b["people"],
                b["price"], b["status"], b["created"], b["instagram"], b["discount"], b["gender"],
                b["insta_status"], b["lang"], b["source"])
        q = f"INSERT INTO bookings ({BOOKING_COLS}) VALUES ({','.join('?' * len(vals))})"
        if PG:
            return c.one(q + " RETURNING id", vals)[0]
        return c.run(q, vals).lastrowid


def move_if_free(booking_id: int, start: str, end: str, gap: int = 0) -> bool:
    """Bronni boshqa vaqtga ko'chirish — xuddi band qilishdek qulf ostida, o'zini hisobga olmay tekshiradi."""
    with conn(tx=True) as c:
        b = c.one("SELECT room FROM bookings WHERE id=?", (booking_id,))
        if not b:
            return False
        _lock_room(c, b[0])
        if _clash(c, b[0], start, end, gap, skip=booking_id):
            return False
        return c.count("UPDATE bookings SET start=?, \"end\"=?, status='pending', reminded=0 WHERE id=? AND status IN (?,?)",
                       (start, end, booking_id, *ACTIVE)) == 1


def clashes(room: str, start: str, end: str):
    """Shu oraliqqa tushadigan faol bronlar (yopishdan oldin ko'rsatish uchun)."""
    with conn() as c:
        return c.rows("SELECT * FROM bookings WHERE room=? AND status IN (?,?) AND start < ? AND \"end\" > ? ORDER BY start",
                      (room, *ACTIVE, end, start))


def intervals(room: str, frm: datetime, to: datetime, gap: int = 0, skip: int = 0) -> list[tuple[datetime, datetime]]:
    """Shu oraliqqa tegadigan band vaqtlar. Bronlar ikki tomonga gap daqiqaga kengaytiriladi, yopilgan vaqt — yo'q."""
    g = timedelta(minutes=gap)
    with conn() as c:
        rows = c.rows("SELECT start, \"end\", source FROM bookings WHERE room=? AND id<>? AND status IN (?,?) AND start < ? AND \"end\" > ?",
                      (room, skip, *ACTIVE, (to + g).isoformat(timespec="minutes"), (frm - g).isoformat(timespec="minutes")))
    return [(datetime.fromisoformat(r[0]) - (g if r[2] != "block" else timedelta()),
             datetime.fromisoformat(r[1]) + (g if r[2] != "block" else timedelta())) for r in rows]


def is_free(room: str, start: datetime, end: datetime) -> bool:
    return not intervals(room, start, end)


def decide(booking_id: int, status: str) -> bool:
    """Faqat 'kutilmoqda' bronni o'zgartiradi (ikki admin bir vaqtda bossa ham bir marta)."""
    with conn() as c:
        return c.count("UPDATE bookings SET status=? WHERE id=? AND status='pending'", (status, booking_id)) == 1


def get(booking_id: int):
    with conn() as c:
        return c.one("SELECT * FROM bookings WHERE id=?", (booking_id,))


def set_status(booking_id: int, status: str):
    with conn() as c:
        c.run("UPDATE bookings SET status=? WHERE id=?", (status, booking_id))


def set_field(booking_id: int, field: str, value):
    assert field in ("reminded", "asked_review", "rating", "feedback")
    with conn() as c:
        c.run(f"UPDATE bookings SET {field}=? WHERE id=?", (value, booking_id))


def upcoming(now: datetime, limit=200):
    with conn() as c:
        return c.rows("SELECT * FROM bookings WHERE \"end\" > ? AND status IN (?,?) ORDER BY start LIMIT ?",
                      (now.isoformat(timespec="minutes"), *ACTIVE, limit))


def user_bookings(user_id: int, now: datetime):
    with conn() as c:
        return c.rows("SELECT * FROM bookings WHERE user_id=? AND \"end\" > ? AND status IN (?,?) ORDER BY start",
                      (user_id, now.isoformat(timespec="minutes"), *ACTIVE))


def between(start: datetime, end: datetime, active_only=True):
    q = "SELECT * FROM bookings WHERE start >= ? AND start < ?"
    args = [start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")]
    if active_only:
        q += " AND status IN (?,?)"
        args += list(ACTIVE)
    with conn() as c:
        return c.rows(q + " ORDER BY start", args)


def due_reminders(now: datetime, before: timedelta):
    """Tasdiqlangan, hali eslatilmagan, boshlanishiga `before` dan kam qolgan bronlar."""
    with conn() as c:
        return c.rows("SELECT * FROM bookings WHERE status='confirmed' AND reminded=0 AND user_id<>0 AND start > ? AND start <= ?",
                      (now.isoformat(timespec="minutes"), (now + before).isoformat(timespec="minutes")))


def due_reviews(now: datetime, after: timedelta):
    """Tugaganiga `after` bo'lgan (lekin 1 kundan oshmagan), baho so'ralmagan bronlar."""
    with conn() as c:
        return c.rows("SELECT * FROM bookings WHERE status='confirmed' AND asked_review=0 AND user_id<>0 AND \"end\" <= ? AND \"end\" > ?",
                      ((now - after).isoformat(timespec="minutes"), (now - timedelta(days=1)).isoformat(timespec="minutes")))


def next_event(now: datetime, before: timedelta, after: timedelta) -> datetime | None:
    """Keyingi eslatma yoki baho so'rash vaqti (bo'lmasa None)."""
    with conn() as c:
        s = c.one("SELECT MIN(start) FROM bookings WHERE status='confirmed' AND reminded=0 AND user_id<>0 AND start > ?",
                  (now.isoformat(timespec="minutes"),))[0]
        e = c.one("SELECT MIN(\"end\") FROM bookings WHERE status='confirmed' AND asked_review=0 AND user_id<>0 AND \"end\" > ?",
                  ((now - timedelta(days=1)).isoformat(timespec="minutes"),))[0]
    times = ([datetime.fromisoformat(s) - before] if s else []) + ([datetime.fromisoformat(e) + after] if e else [])
    return min(times) if times else None


def all_rows():
    with conn() as c:
        return c.rows("SELECT * FROM bookings ORDER BY start")
