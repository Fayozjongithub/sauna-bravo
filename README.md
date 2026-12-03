# Bravo — sauna va basseyn · Telegram bron boti (@bravo_saunabot)

## Ish vaqtlari va narxlar (config.py → ROOMS)
| Joy | Kim uchun | Vaqt | Narx |
|---|---|---|---|
| Sauna + basseyn | Erkaklar | 17:30 – 23:00 | 1 kishi: 250 000 so'm / 2 soat, 125 000 / 1 soat |
| Sauna + basseyn | Ayollar | 08:00 – 16:00 | xuddi shunday |
| Premium sauna + basseyn | farqi yo'q | 08:00 – 02:00 | butun zal: 1 500 000 / 2 soat, 750 000 / 1 soat |

Boshlanish vaqtlari 30 daqiqa qadam bilan (17:30, 18:00 …). Instagram obunachilariga 10% chegirma.

## Bir vaqtga faqat bitta bron
`db.add_if_free()` — tekshirish va yozish bitta qulflangan SQLite tranzaksiyasida (BEGIN IMMEDIATE).
Bir vaqtda 20 kishi bossa ham faqat bittasi band qiladi. Server har bronni o'zi qayta tekshiradi:
jins seansi, ish vaqti, o'tgan vaqt, kesishuv.

## Adminlar (maxfiy kalit)
Kalit: `config.py` → `ADMIN_KEY`. Admin bo'lish:
- botga `/admin KALIT` (xabar avtomatik o'chiriladi), yoki
- bron sahifasida pastdagi "Xodimlar uchun" → kalit.

Admin har yangi bronni darhol oladi (Tasdiqlash / Rad etish) va sahifada "Bronlar" panelini ko'radi.
Buyruqlar: `/admin`, `/bugun`, `/ertaga`, `/hafta`, `/export`, `/adminlar`, `/chiqish`.

## Ishga tushirish
```
pip install -r requirements.txt
python bot.py
```
`tools/cloudflared.exe` vaqtinchalik https manzil ochadi (har ishga tushganda yangi). Doimiy manzil uchun
serverga qo'yib, `WEBAPP_URL` ni yozing.

## Suratlar
Namuna suratlar Unsplash'dan. O'zingiznikini qo'ying: `assets/rooms/klassik/`, `assets/rooms/premium/`,
`assets/welcome_photo.jpg`.
