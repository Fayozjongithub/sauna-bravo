"""Mijozlarga ko'rinadigan matnlar: o'zbek, rus, ingliz. (Admin xabarlari o'zbekcha qoladi.)"""

LANGS = ("uz", "ru", "en")
DEFAULT = "uz"
LANG_BUTTONS = {"uz": "🇺🇿 O'zbekcha", "ru": "🇷🇺 Русский", "en": "🇬🇧 English"}

MONTHS = {
    "uz": ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
    "ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
}
WEEKDAYS = {  # dushanbadan boshlab
    "uz": ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"],
    "ru": ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
GENDERS = {
    "uz": {"erkak": "Erkaklar", "ayol": "Ayollar"},
    "ru": {"erkak": "Мужчины", "ayol": "Женщины"},
    "en": {"erkak": "Men", "ayol": "Women"},
}

T = {
    "welcome": {
        "uz": "<b>Bravo — sauna va basseyn</b>\n\nIssiq sauna, salqin basseyn va sokinlik.\nJoyni bir daqiqada band qiling.",
        "ru": "<b>Bravo — сауна и бассейн</b>\n\nЖаркая сауна, прохладный бассейн и тишина.\nЗабронируйте место за минуту.",
        "en": "<b>Bravo — sauna & pool</b>\n\nHot sauna, cool pool and calm.\nBook your spot in a minute.",
    },
    "choose_lang": {"uz": "Tilni tanlang", "ru": "Выберите язык", "en": "Choose your language"},
    "btn_book": {"uz": "Joy band qilish", "ru": "Забронировать", "en": "Book now"},
    "btn_prices": {"uz": "Narxlar va vaqtlar", "ru": "Цены и время", "en": "Prices & hours"},
    "btn_my": {"uz": "Mening bronlarim", "ru": "Мои брони", "en": "My bookings"},
    "btn_contact": {"uz": "Manzil va aloqa", "ru": "Адрес и контакты", "en": "Address & contacts"},
    "btn_call": {"uz": "📞 Narxni kelishish", "ru": "📞 Договориться о цене", "en": "📞 Discuss the price"},
    "call_now": {"uz": "📞 Qo'ng'iroq qilish", "ru": "📞 Позвонить", "en": "📞 Call now"},
    "call_text": {
        "uz": "<b>Narx bo'yicha kelishish uchun biz bilan bog'laning</b>\n\nKatta guruh, tadbir yoki maxsus shartlar bo'yicha gaplashamiz.\n{phone}",
        "ru": "<b>Свяжитесь с нами, чтобы договориться о цене</b>\n\nОбсудим большую компанию, мероприятие или особые условия.\n{phone}",
        "en": "<b>Contact us to discuss the price</b>\n\nWe can discuss large groups, events or special terms.\n{phone}",
    },
    "btn_lang": {"uz": "🌐 Til", "ru": "🌐 Язык", "en": "🌐 Language"},
    "placeholder": {"uz": "Bravo — sauna va basseyn", "ru": "Bravo — сауна и бассейн", "en": "Bravo — sauna & pool"},
    "prices_title": {"uz": "Narxlar va vaqtlar", "ru": "Цены и время работы", "en": "Prices & hours"},
    "per_person": {"uz": "1 kishi uchun", "ru": "за 1 человека", "en": "per person"},
    "whole_hall": {"uz": "butun zal uchun", "ru": "за весь зал", "en": "for the whole hall"},
    "hours_n": {"uz": "{n} soat", "ru": "{n} ч", "en": "{n} h"},
    "extra_note": {
        "uz": "{n} kishigacha narx o'zgarmaydi, undan ortiq har bir kishi uchun +{price}",
        "ru": "До {n} человек цена не меняется, за каждого сверх — +{price}",
        "en": "Up to {n} guests the price is the same, each extra guest +{price}",
    },
    "insta_offer": {
        "uz": "Instagram sahifamizga obuna bo'lsangiz — <b>{d}% chegirma</b>",
        "ru": "Подпишитесь на наш Instagram — <b>скидка {d}%</b>",
        "en": "Follow our Instagram — <b>{d}% off</b>",
    },
    "included": {"uz": "Narxga kiradi:", "ru": "В стоимость входит:", "en": "Included in the price:"},
    "sched_mixed": {"uz": "Erkak-ayol farqi yo'q", "ru": "Для всех", "en": "Open to everyone"},
    "sched_gender": {"uz": "{g} vaqti", "ru": "{g}", "en": "{g}"},
    "no_bookings": {"uz": "Hozircha faol broningiz yo'q.", "ru": "У вас пока нет активных броней.", "en": "You have no active bookings yet."},
    "cancel_booking": {"uz": "Bronni bekor qilish", "ru": "Отменить бронь", "en": "Cancel booking"},
    "cannot_cancel": {"uz": "Bu bronni bekor qilib bo'lmaydi", "ru": "Эту бронь нельзя отменить", "en": "This booking can't be cancelled"},
    "cancelled": {"uz": "Bekor qilindi", "ru": "Отменено", "en": "Cancelled"},
    "l_date": {"uz": "Sana", "ru": "Дата", "en": "Date"},
    "l_time": {"uz": "Vaqt", "ru": "Время", "en": "Time"},
    "l_guests": {"uz": "Mehmonlar", "ru": "Гости", "en": "Guests"},
    "l_session": {"uz": "Seans", "ru": "Сеанс", "en": "Session"},
    "l_price": {"uz": "Narx", "ru": "Цена", "en": "Price"},
    "l_total": {"uz": "Jami", "ru": "Итого", "en": "Total"},
    "people_n": {"uz": "{n} kishi", "ru": "{n} чел.", "en": "{n} guests"},
    "l_insta": {"uz": "Instagram chegirmasi", "ru": "Скидка Instagram", "en": "Instagram discount"},
    "insta_pending": {"uz": "administrator tekshiradi", "ru": "проверит администратор", "en": "to be checked by staff"},
    "tz_note": {"uz": "Toshkent vaqti", "ru": "время Ташкента", "en": "Tashkent time"},
    "st_pending": {"uz": "⏳ Kutilmoqda", "ru": "⏳ Ожидает", "en": "⏳ Pending"},
    "st_confirmed": {"uz": "✅ Tasdiqlangan", "ru": "✅ Подтверждено", "en": "✅ Confirmed"},
    "st_rejected": {"uz": "❌ Rad etilgan", "ru": "❌ Отклонено", "en": "❌ Declined"},
    "st_cancelled": {"uz": "🚫 Bekor qilingan", "ru": "🚫 Отменено", "en": "🚫 Cancelled"},
    "received": {
        "uz": "<b>Rahmat, {name}!</b>\nBron №{id} qabul qilindi. Administrator tasdiqlagach xabar beramiz.",
        "ru": "<b>Спасибо, {name}!</b>\nБронь №{id} принята. Сообщим, когда администратор подтвердит.",
        "en": "<b>Thank you, {name}!</b>\nBooking #{id} received. We'll message you once staff confirm it.",
    },
    "confirmed_msg": {"uz": "✅ <b>Broningiz tasdiqlandi.</b> Sizni kutamiz.", "ru": "✅ <b>Бронь подтверждена.</b> Ждём вас.", "en": "✅ <b>Your booking is confirmed.</b> See you soon."},
    "rejected_msg": {
        "uz": "Afsuski, bu vaqtga bronni tasdiqlay olmadik.\nBatafsil: {phone}",
        "ru": "К сожалению, мы не смогли подтвердить бронь на это время.\nПодробнее: {phone}",
        "en": "Sorry, we couldn't confirm this booking.\nDetails: {phone}",
    },
    "insta_ok": {
        "uz": "📸 Instagram obunangiz tasdiqlandi — {d}% chegirma saqlab qolindi. Rahmat!",
        "ru": "📸 Подписка в Instagram подтверждена — скидка {d}% сохранена. Спасибо!",
        "en": "📸 Your Instagram follow is confirmed — the {d}% discount stays. Thank you!",
    },
    "insta_no": {
        "uz": "📸 Instagram obunangiz topilmadi, shuning uchun chegirma olib tashlandi.\nYangi narx: <b>{price}</b>\nObuna bo'lsangiz, keyingi broningizda chegirma yana beriladi.",
        "ru": "📸 Подписка в Instagram не найдена, поэтому скидка снята.\nНовая цена: <b>{price}</b>\nПодпишитесь — и скидка будет в следующий раз.",
        "en": "📸 We couldn't find your Instagram follow, so the discount was removed.\nNew price: <b>{price}</b>\nFollow us and you'll get it next time.",
    },
    "remind": {
        "uz": "<b>{when} soat {time} da sizni kutamiz.</b>\n\n{room} · {people}\nKechikib qolsangiz, oldindan xabar bering: {phone}",
        "ru": "<b>{when} в {time} ждём вас.</b>\n\n{room} · {people}\nЕсли опаздываете, предупредите: {phone}",
        "en": "<b>{when} at {time} we're expecting you.</b>\n\n{room} · {people}\nRunning late? Let us know: {phone}",
    },
    "today": {"uz": "Bugun", "ru": "Сегодня", "en": "Today"},
    "tomorrow": {"uz": "Ertaga", "ru": "Завтра", "en": "Tomorrow"},
    "review_q": {"uz": "<b>{name}, dam olish qanday o'tdi?</b>\nBahoyingizni tanlang:", "ru": "<b>{name}, как прошёл отдых?</b>\nПоставьте оценку:", "en": "<b>{name}, how was your visit?</b>\nPlease rate it:"},
    "review_hi": {
        "uz": "<b>Rahmat!</b> Sizni yana kutamiz.\nTaassurotingizni Instagram'da bo'lishsangiz, biz uchun katta yordam bo'ladi.",
        "ru": "<b>Спасибо!</b> Ждём вас снова.\nПоделитесь впечатлениями в Instagram — это очень нам поможет.",
        "en": "<b>Thank you!</b> Hope to see you again.\nSharing it on Instagram would help us a lot.",
    },
    "review_lo": {"uz": "Rahmat. <b>Nima yoqmadi?</b> Bir-ikki so'z yozing — tuzatamiz.", "ru": "Спасибо. <b>Что не понравилось?</b> Напишите пару слов — исправим.", "en": "Thank you. <b>What went wrong?</b> A few words help us fix it."},
    "feedback_thanks": {"uz": "Rahmat! Fikringiz rahbariyatga yetkazildi.", "ru": "Спасибо! Ваш отзыв передан руководству.", "en": "Thank you! Your feedback was passed to management."},
    "book_again": {"uz": "Yana band qilish", "ru": "Забронировать снова", "en": "Book again"},
    "webapp_off": {
        "uz": "Bron sahifasi hozir ochilmadi. Birozdan keyin qayta urinib ko'ring yoki qo'ng'iroq qiling: {phone}",
        "ru": "Страница бронирования сейчас недоступна. Попробуйте позже или позвоните: {phone}",
        "en": "The booking page is unavailable right now. Please try later or call: {phone}",
    },
    "move_btn": {"uz": "Boshqa vaqtga ko'chirish", "ru": "Перенести на другое время", "en": "Move to another time"},
    "move_day": {"uz": "Bron №{id}: qaysi kunga ko'chiramiz?", "ru": "Бронь №{id}: на какой день перенести?", "en": "Booking #{id}: which day?"},
    "move_time": {"uz": "{date}: bo'sh vaqtni tanlang ({h})", "ru": "{date}: выберите свободное время ({h})", "en": "{date}: pick a free time ({h})"},
    "move_none": {"uz": "Bu kunda bo'sh vaqt yo'q, boshqa kunni tanlang", "ru": "На этот день свободного времени нет", "en": "No free time this day"},
    "moved": {
        "uz": "🔁 <b>Bron ko'chirildi.</b> Administrator yangi vaqtni tasdiqlagach xabar beramiz.",
        "ru": "🔁 <b>Бронь перенесена.</b> Сообщим, когда администратор подтвердит новое время.",
        "en": "🔁 <b>Booking moved.</b> We'll message you once staff confirm the new time.",
    },
    "move_fail": {"uz": "Bu vaqt hozirgina band bo'ldi, boshqasini tanlang", "ru": "Это время только что заняли, выберите другое", "en": "That time was just taken, pick another"},
    "too_late": {
        "uz": "Boshlanishiga {h} soatdan kam qoldi — bronni o'zgartirish uchun qo'ng'iroq qiling: {phone}",
        "ru": "До начала меньше {h} ч — чтобы изменить бронь, позвоните: {phone}",
        "en": "Less than {h} h before start — please call to change it: {phone}",
    },
    "rules": {
        "uz": "Bronni boshlanishidan {h} soat oldingacha bepul bekor qilish yoki boshqa vaqtga ko'chirish mumkin («Mening bronlarim»).",
        "ru": "Бронь можно бесплатно отменить или перенести не позднее чем за {h} ч до начала («Мои брони»).",
        "en": "You can cancel or move a booking for free up to {h} h before it starts (“My bookings”).",
    },
    "map": {"uz": "Xaritada ochish", "ru": "Открыть на карте", "en": "Open map"},
    "taxi": {"uz": "Taksi chaqirish", "ru": "Вызвать такси", "en": "Call a taxi"},
}


def norm(lang: str | None) -> str:
    """Telegram'ning language_code ('ru', 'en-US' ...) yoki saqlangan tilni bizning tilga moslaydi."""
    if not lang:
        return DEFAULT
    lang = lang.lower()[:2]
    return lang if lang in LANGS else ("ru" if lang in ("kk", "ky", "tg", "be", "uk") else DEFAULT)


def t(lang: str, key: str, **kw) -> str:
    s = T[key].get(lang) or T[key][DEFAULT]
    return s.format(**kw) if kw else s


def all_texts(key: str) -> set[str]:
    """Tugma matni qaysi tilda bosilgan bo'lsa ham tanib olish uchun."""
    return set(T[key].values())
