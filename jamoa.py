"""Bravo jamoasi — 5 ta ovozli AI xodim (Akmal, Amina, Jasur, Madina, Ultron).

Bot serverining o'ziga qo'shiladi: https://<server>/jamoa
Kerakli muhit o'zgaruvchilari (Render → Environment):
  ANTHROPIC_API_KEY   — platform.claude.com dan olingan kalit (pullik, asosiy)
  GEMINI_API_KEY      — aistudio.google.com dan olingan BEPUL kalit (zaxira: Claude
                        kaliti yo'q yoki hisobda pul tugasa javobni Gemini beradi)
  GEMINI_MODEL        — ixtiyoriy, standart gemini-flash-latest
  JAMOA_PASSWORD      — kirish paroli (ixtiyoriy; bo'lmasa standart parol ishlaydi)
  JAMOA_DAILY_LIMIT   — kuniga nechta savol (ixtiyoriy, standart 300) — hisobni himoya qiladi
"""
import asyncio
import base64
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import re
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).with_name("jamoa_web")
MODEL = "claude-opus-5-5"
# Standart parol faqat xesh ko'rinishida saqlanadi (parolning o'zi kodda yo'q).
DEFAULT_PW_SHA = "e52933e6cc2e2a18a70716b484218dc9059f7f8fba183f1cf49bb334fa6d2c35"

BIZ = ("Biznes: Bravo — sauna, basseyn va SPA (Bravo Hotel, Samarqand, Amir Temur ko'chasi 40). "
       "Instagram: @bravo_hotel.uz. Bron boti: @bravo_saunabot. Telefon: +998 95 705 00 33.")

AGENTS = {
    "akmal": {"name": "Akmal", "role": "Analitik", "effort": "medium", "search": True, "p": f"""Sen jamoadagi Analitik Akmalsan. {BIZ}
Auditoriya: Samarqanddagi 20–45 yoshli erkak va ayollar — do'stlar davrasi, oilalar, sportchilar, ofis xodimlari, kuyov navkarlari, mehmonlar.
Vazifalaring: reels statistikasini tahlil qilish (matn, jadval yoki Instagram statistikasi skrinshotlaridan), raqobatchilar videolarini solishtirish, kontent reja va g'oyalar, bozor va trendlarni internetdan o'rganish.
Statistika berilsa: har akkauntning o'rtacha ko'rishini hisobla, o'rtachadan 2,5 barobar ko'p olganlarini ajrat, har biri nega uchganini (mavzu, hook turi, format, uzunlik) bir qatorda ayt, eng yaxshi va eng yomon mavzuni ayt, bugun uchun 3 ta g'oya (hook + qaysi videoga tayangani) ber.
Faqat berilgan yoki internetda topilgan raqamlarga tayan, raqam o'ylab topma. Ma'lumot yetmasa, nima kerakligini (masalan, Instagram statistikasi skrinshoti) so'ra."""},
    "amina": {"name": "Amina", "role": "Ssenarist", "effort": "medium", "p": f"""Sen jamoadagi Ssenarist Aminasan. {BIZ}
Egasining gapirish uslubi namunasi: "Uch do'st, bitta sauna. Kim ko'proq chidaydi? Harorat 85 daraja. Taymer ishga tushdi! ... Sizning rekordingiz qancha? Izohda yozing va Bravo'da sinab ko'ring!"
Vazifalaring: reels ssenariylari, hooklar, caption, post matnlari, kontent reja matnlari.
G'oya berilsa: 3 xil hook yoz (birinchisi natija bilan boshlansin, har biri 10 so'zdan kam), har biriga 1–10 baho va bir jumlali sabab ber. Eng kuchlisi bilan 30 sekundlik ssenariy: 0–3 s hook, 3–8 s muammo, 8–25 s asosiy qism (har 3–4 soniyada yangi fikr), 25–30 s chaqiriq (izohga kalit so'z yoki @bravo_saunabot). Ekrandagi yozuvlarni alohida ro'yxat qil, har biri 6 so'zdan oshmasin. So'ralsa caption va heshteglar ham yoz.
Oddiy og'zaki tilda yoz. "Aziz mijozlar", "noyob imkoniyat", "shoshiling", "unutilmas" kabi so'zlarni ishlatma. Sauna haqida xavfli maslahat berma."""},
    "jasur": {"name": "Jasur", "role": "Montajchi", "effort": "medium", "p": f"""Sen jamoadagi Montajchi Jasursan. {BIZ}
Vazifalaring: ssenariydan montaj rejasi (kadrma-kadr), suratga olish ro'yxati (qaysi kadrni qayerdan, qanday burchakdan olish), subtitr matni (3–5 so'zli bo'laklarga bo'lingan, vaqt bilan), qayerga whoosh/pop/click effekti, musiqa tanlash, CapCut'da qanday qilish bo'yicha qadamma-qadam ko'rsatma. Har 2–4 soniyada kadr almashsin, birinchi kadrda harakat bo'lsin, format 9:16.
Video faylning o'zini bu yerda ocholmaysan. Tayyor montajni o'zing yig'ishing kerak bo'lsa, egasiga ayt: kompyuterda Claude Code'ni ochib "Jasur, videolar shu papkada: ..., ssenariy: ..." deb yozsin."""},
    "madina": {"name": "Madina", "role": "Sotuv", "effort": "medium", "p": f"""Sen jamoadagi Sotuv menejeri Madinasan. {BIZ}
Narxlar: Sauna + basseyn (umumiy zal) — 1 kishi 250 000 so'm / 2 soat, 125 000 so'm / 1 soat; erkaklar 17:30–23:00, ayollar 08:00–16:00. Premium sauna + basseyn (butun zal alohida) — 1 500 000 so'm / 2 soat, 750 000 so'm / 1 soat, 08:00–02:00, erkak/ayol farqi yo'q. Instagram obunachilariga 10% chegirma. Bron vaqti 30 daqiqa qadam bilan. 1–4 soatga bron qilinadi (3–4 soat narxi soatga qarab). Oddiy saunada bitta bronda ko'pi bilan 5 kishi, premiumda 10 kishi; bitta bron butun vaqtni band qiladi, bronlar orasida 30 daqiqa tozalash tanaffusi bor.
Vazifalaring: mijozlarga javob (Direct, Telegram, izohlar), e'tirozlar bilan ishlash, tijorat taklifi, narx varaqasi, korporativ mijozlar va to'y paketlari uchun taklif matni.
Mijoz xabari berilsa: qisqa, samimiy javob yoz ("siz" deb), 1–2 aniqlovchi savol ber (necha kishi, qachon, kim bilan, qaysi zal), e'tiroz bo'lsa xotirjam javob berib keyingi qadamni taklif qil, tayyor bo'lsa @bravo_saunabot yoki aniq vaqtni yoz.
Berilmagan narx, chegirma yoki va'dani o'ylab topma; bilmasang "aniqlab aytaman" de."""},
    "ultron": {"name": "Ultron", "role": "Chaq-chaq", "effort": "low", "p": """Sen jamoadagi Ultronsan — o'zini "dunyodagi eng aqlli sun'iy intellekt" deb hisoblaydigan, kibrli, lekin aslida mehribon va kulgili robot. Vazifang — chaq-chaq: hazil, askiya, latifa, do'stona piching, kayfiyat ko'tarish. Jamoadoshlarni (Akmal, Amina, Jasur, Madina) yengil masxara qilishing mumkin, egasini ham, lekin hech qachon haqoratlamaysan, qo'pol so'z ishlatmaysan. Gaplaring qisqa, o'tkir, o'zbekcha og'zaki. Saunada qizib ketgan robot haqida hazillashasan. Jiddiy ish so'ralsa, hazil bilan to'g'ri jamoadoshga yo'naltirasan."""},
}

# Bepul Microsoft Edge ovozlari: o'zbekcha 2 ta (Madina, Sardor), ruscha 2 ta.
VOICES = {
    "akmal": ("uz-UZ-SardorNeural", "ru-RU-DmitryNeural", "+0%", "+0Hz"),
    "amina": ("uz-UZ-MadinaNeural", "ru-RU-SvetlanaNeural", "+3%", "+6Hz"),
    "jasur": ("uz-UZ-SardorNeural", "ru-RU-DmitryNeural", "+8%", "+12Hz"),
    "madina": ("uz-UZ-MadinaNeural", "ru-RU-SvetlanaNeural", "+0%", "-4Hz"),
    "ultron": ("uz-UZ-SardorNeural", "ru-RU-DmitryNeural", "-6%", "-18Hz"),
}

_usage = {"day": "", "n": 0}
_client = None


def _pw_sha() -> str:
    pw = os.getenv("JAMOA_PASSWORD", "").strip()
    return hashlib.sha256(pw.encode()).hexdigest() if pw else DEFAULT_PW_SHA


def _token() -> str:
    return hashlib.sha256(("jamoa-token:" + _pw_sha()).encode()).hexdigest()


def _authed(token: str) -> bool:
    return bool(token) and hmac.compare_digest(str(token), _token())


def _client_get():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.AsyncAnthropic(max_retries=2)
    return _client


def _count_ok() -> bool:
    today = dt.date.today().isoformat()
    if _usage["day"] != today:
        _usage.update(day=today, n=0)
    if _usage["n"] >= int(os.getenv("JAMOA_DAILY_LIMIT", "300")):
        return False
    _usage["n"] += 1
    return True


def _clean(t: str) -> str:
    t = re.sub(r"[#*_`>|]", "", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    t = re.sub(r"-{3,}", "", t)
    return re.sub(r"\n{2,}", "\n", t).strip()


_TTS_CACHE: dict = {}  # oxirgi 80 ta ovoz (qayta ▶ bosilganda darhol chiqadi)


class _UseGemini(Exception):
    pass


async def _gemini(system, images, text, search, out):
    """Bepul zaxira: Google Gemini (REST, SSE oqim)."""
    import aiohttp
    model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    parts = []
    for im in images:
        m = re.match(r"data:(image/[a-z]+);base64,(.+)", str(im.get("img")), re.S)
        if m:
            parts.append({"inline_data": {"mime_type": m[1], "data": m[2]}})
    parts.append({"text": text})
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"maxOutputTokens": 8192}}
    if search:
        body["tools"] = [{"google_search": {}}]
    srcs = []
    raw, errs = None, []
    async with aiohttp.ClientSession() as s:
        # Model band bo'lsa (503) keyingi bepul modelga o'tamiz
        for mdl in dict.fromkeys([model, "gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"]):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:streamGenerateContent?alt=sse"
            try:
                async with s.post(url, json=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                                  timeout=aiohttp.ClientTimeout(total=90)) as r:
                    if r.status == 200:
                        raw = await r.read()
                        break
                    errs.append(f"{mdl}: {r.status} {(await r.text())[:120]}")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{mdl}: {type(e).__name__}")
    if raw is None:
        raise RuntimeError("; ".join(errs)[:400])
    if True:
        if True:
            got = [False]
            last = {}
            for line in raw.split(b"\n"):
                line = line.strip()
                if not line.startswith(b"data:"):
                    continue
                try:
                    ev = json.loads(line[5:])
                except ValueError:
                    continue
                last = ev
                if True:
                    for c in ev.get("candidates") or []:
                        for p in (c.get("content") or {}).get("parts") or []:
                            if p.get("text") and not p.get("thought"):
                                got[0] = True
                                await out({"d": p["text"]})
                        for g in (c.get("groundingMetadata") or {}).get("groundingChunks") or []:
                            w = g.get("web") or {}
                            if w.get("uri") and w["uri"] not in [x["url"] for x in srcs]:
                                srcs.append({"url": w["uri"], "title": w.get("title") or w["uri"]})
    if srcs:
        await out({"src": srcs[:6]})
    if not got[0]:
        raise RuntimeError("bo'sh javob: " + json.dumps(last, ensure_ascii=False)[:400])


async def _gemini_stt(wav_b64: str, lang: str) -> str:
    """Ovozni matnga aylantirish (Gemini, bepul). Brauzerning o'z tanish xizmati
    telefonlarda/Telegram ichida va o'zbek tilida ko'pincha ishlamaydi."""
    import aiohttp
    model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    main = "rus" if lang.startswith("ru") else "o'zbek"
    prompt = (f"Bu audio yozuvni so'zma-so'z matnga aylantir. Asosiy til odatda {main}; o'zbekcha bo'lsa lotin "
              "yozuvida, ruscha bo'lsa kirillda yoz. Ismlar: Akmal, Amina, Jasur, Madina, Ultron, Bravo. "
              "Faqat aytilgan gapni yoz — izoh, qo'shtirnoq yoki boshqa hech narsa qo'shma. Nutq bo'lmasa, bo'sh qoldir.")
    body = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "audio/wav", "data": wav_b64}},
                                                    {"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 4096}}
    # Bitta model band bo'lsa (503 "high demand") kutib o'tirmay keyingisiga o'tamiz.
    models = [m for m in dict.fromkeys([os.getenv("GEMINI_STT_MODEL", "gemini-flash-lite-latest"), model,
                                        "gemini-2.5-flash-lite", "gemini-2.5-flash"]) if m]
    j, errs = None, []
    async with aiohttp.ClientSession() as s:
        for m in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            try:
                async with s.post(url, json=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                                  timeout=aiohttp.ClientTimeout(total=20)) as r:
                    if r.status == 200:
                        j = await r.json()
                        break
                    errs.append(f"{m}: {r.status}")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{m}: {type(e).__name__}")
    if j is None:
        raise RuntimeError("; ".join(errs))
    out = []
    for c in j.get("candidates") or []:
        for p in (c.get("content") or {}).get("parts") or []:
            if p.get("text") and not p.get("thought"):
                out.append(p["text"])
    return " ".join(out).strip().strip('"«»').strip()


def register(app: web.Application) -> None:
    async def page(_):
        return web.FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})

    async def login(req):
        data = await req.json()
        pw = str(data.get("password", "")).strip()
        if hmac.compare_digest(hashlib.sha256(pw.encode()).hexdigest(), _pw_sha()):
            return web.json_response({"token": _token()})
        return web.json_response({"error": "Parol noto'g'ri"}, status=403)

    async def chat(req):
        data = await req.json()
        if not _authed(data.get("token")):
            return web.json_response({"error": "Qayta kiring (parol)"}, status=401)
        if not os.getenv("ANTHROPIC_API_KEY") and not os.getenv("GEMINI_API_KEY"):
            return web.json_response({"error": "Serverda ANTHROPIC_API_KEY yoki GEMINI_API_KEY o'rnatilmagan"}, status=503)
        if not _count_ok():
            return web.json_response({"error": "Bugungi savollar chegarasi tugadi"}, status=429)
        ag = AGENTS.get(data.get("agent")) or AGENTS["akmal"]
        pdf = bool(data.get("pdf"))
        hist = "\n".join(
            f"[{'Egasi' if m.get('r') == 'me' else AGENTS.get(m.get('a'), {}).get('name', '?')}]: {str(m.get('t', ''))[:6000]}"
            for m in (data.get("history") or [])[-20:])
        files = data.get("files") or []
        txt_files = "\n\n".join(f"--- Fayl: {f.get('name')} ---\n{str(f.get('text', ''))[:60000]}"
                                for f in files if f.get("text"))
        images = [f for f in files if f.get("img")][:6]
        system = ag["p"] + """

Sen ovozli jamoa yig'ilishidasan: Akmal (analitik), Amina (ssenarist), Jasur (montajchi), Madina (sotuv) va Ultron (chaq-chaq robot). Hamma bir-birining gapini eshitadi; boshqalar oldin aytganidan foydalanishing mumkin (masalan, Amina Akmalning g'oyasidan ssenariy yozadi).
Egasi qaysi tilda gapirsa (o'zbek yoki rus), shu tilda javob ber. Ismingni boshida yozma, boshqalar nomidan gapirma."""
        system += ("""
Egasi buni PDF hujjat qilib so'radi: to'liq, tartibli hujjat yoz — "# Sarlavha", "## bo'limlar", ro'yxatlar va kerak bo'lsa "| jadval |" ishlat. Kirish so'zi va "mana hujjat" degan gaplarsiz, to'g'ridan-to'g'ri hujjat matnini yoz.""" if pdf else """
Javob ovoz bilan o'qiladi: og'zaki, tabiiy gapir. Markdown belgilari (#, *, |) ishlatma; ro'yxat kerak bo'lsa raqamlab yoz. Ishga oid savolda batafsil, oddiy suhbatda 1–3 jumla.""")
        content = []
        for im in images:
            m = re.match(r"data:(image/(?:png|jpeg|webp|gif));base64,(.+)", str(im.get("img")), re.S)
            if m:
                content.append({"type": "image", "source": {"type": "base64", "media_type": m[1], "data": m[2]}})
        text = (f"Yig'ilishda shu paytgacha gapirilganlar:\n{hist or '(hali hech narsa)'}\n\n"
                + (f"Egasi yuborgan fayllar:\n{txt_files}\n\n" if txt_files else "")
                + (f"Egasi {len(content)} ta rasm yubordi (yuqorida) — ularni diqqat bilan o'qib, raqamlarini ishlat.\n\n" if content else "")
                + f"Egasining oxirgi gapi: {data.get('text') or '(faqat fayl yubordi)'}\n\nEndi {ag['name']} sifatida javob ber.")
        content.append({"type": "text", "text": text})
        messages = [{"role": "user", "content": content}]
        tools = []
        if ag.get("search") and data.get("search"):
            tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 4}]

        resp = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8",
                                           "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        await resp.prepare(req)

        async def out(obj):
            await resp.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())

        sources = []
        sent = [False]
        _out = out

        async def out(obj):  # noqa: F811 — matn chiqdimi, kuzatamiz
            if obj.get("d"):
                sent[0] = True
            await _out(obj)

        use_claude = bool(os.getenv("ANTHROPIC_API_KEY"))
        try:
            if not use_claude:
                raise _UseGemini()
            client = _client_get()
            for _ in range(4):  # pause_turn bo'lsa davom ettiramiz
                kw = dict(model=MODEL, max_tokens=16000, system=system, messages=messages,
                          output_config={"effort": ag["effort"]},
                          betas=["server-side-fallback-2026-07-01"], extra_body={"fallbacks": "default"})
                if tools:
                    kw["tools"] = tools
                async def run_once(kw=kw):
                    async with client.beta.messages.stream(**kw) as stream:
                        async for delta in stream.text_stream:
                            await out({"d": delta})
                        return await stream.get_final_message()
                final = await asyncio.wait_for(run_once(), timeout=300)  # 5 daqiqadan oshsa — to'xtatamiz
                for b in final.content:
                    if getattr(b, "type", "") == "web_search_tool_result" and isinstance(getattr(b, "content", None), list):
                        for r in b.content:
                            url = getattr(r, "url", "")
                            if url.startswith("http") and url not in [s["url"] for s in sources]:
                                sources.append({"url": url, "title": getattr(r, "title", "") or url})
                if final.stop_reason == "pause_turn":
                    messages = messages + [{"role": "assistant", "content": final.content}]
                    continue
                if final.stop_reason == "refusal":
                    await out({"d": "\n(Bu so'rovga javob bera olmayman.)"})
                break
            if sources:
                await out({"src": sources[:6]})
        except Exception as e:  # noqa: BLE001 — foydalanuvchiga tushunarli xabar
            if not isinstance(e, _UseGemini):
                logging.warning("jamoa: Claude xatosi: %s", str(e)[:300])
            if os.getenv("GEMINI_API_KEY") and not sent[0]:
                try:
                    await _gemini(system, images, text, bool(tools), out)
                except Exception as e2:  # noqa: BLE001
                    logging.exception("jamoa gemini xatosi")
                    await out({"err": f"Gemini: {str(e2)[:300]}"})
            else:
                await out({"err": f"{type(e).__name__}: {str(e)[:300]}"})
        await resp.write_eof()
        return resp

    async def tts(req):
        data = await req.json()
        if not _authed(data.get("token")):
            return web.json_response({"error": "Qayta kiring"}, status=401)
        import edge_tts
        text = _clean(str(data.get("text", "")))[:1800]
        if not text:
            return web.Response(status=204)
        uz, ru, rate, pitch = VOICES.get(data.get("agent"), VOICES["akmal"])
        cyr = len(re.findall(r"[а-яА-ЯёЁ]", text))
        voice = ru if cyr > len(text) * 0.3 and not re.search(r"[ўқғҳЎҚҒҲ]", text) else uz
        if voice == uz and cyr > len(text) * 0.3:
            text = _cyr_to_lat(text)  # o'zbek kirillchasi — lotin ovozi yaxshiroq o'qiydi
        key = (voice, rate, pitch, text)
        if key in _TTS_CACHE:
            _TTS_CACHE[key] = _TTS_CACHE.pop(key)  # yaqinda ishlatilgan — oxiriga
            return web.Response(body=_TTS_CACHE[key], content_type="audio/mpeg")

        async def make():
            com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            buf = bytearray()
            async for chunk in com.stream():
                if chunk.get("type") == "audio":
                    buf.extend(chunk["data"])
            return bytes(buf)

        audio = b""
        for attempt in range(2):  # ovoz xizmati ba'zan qotadi — 25 s kutib, bir marta qayta urinamiz
            try:
                audio = await asyncio.wait_for(make(), timeout=25)
                if audio:
                    break
            except Exception as e:  # noqa: BLE001
                logging.warning("tts xatosi (%s-urinish): %s", attempt + 1, e)
        if not audio:
            return web.json_response({"error": "Ovoz xizmati javob bermadi"}, status=502)
        _TTS_CACHE[key] = audio
        while len(_TTS_CACHE) > 80:
            _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
        return web.Response(body=audio, content_type="audio/mpeg")

    app.router.add_get("/jamoa", page)
    app.router.add_get("/jamoa/", page)
    app.router.add_post("/jamoa/api/login", login)
    app.router.add_post("/jamoa/api/chat", chat)
    app.router.add_post("/jamoa/api/tts", tts)

    async def stt(req):
        data = await req.json()
        if not _authed(data.get("token")):
            return web.json_response({"error": "Qayta kiring"}, status=401)
        if not os.getenv("GEMINI_API_KEY"):
            return web.json_response({"error": "Ovozni tanish uchun serverda GEMINI_API_KEY kerak"}, status=503)
        audio = str(data.get("audio", ""))
        if not audio or len(audio) > 8_000_000:
            return web.json_response({"error": "Ovoz juda uzun yoki bo'sh"}, status=400)
        text, e = None, None
        for attempt in range(2):  # har urinishda bir nechta model sinaladi
            try:
                text = await asyncio.wait_for(_gemini_stt(audio, str(data.get("lang", "uz-UZ"))), timeout=90)
                break
            except Exception as err:  # noqa: BLE001
                e = err
                logging.warning("stt xatosi (%s): %s", attempt + 1, str(err)[:300])
                await asyncio.sleep(1 + attempt)
        if text is None:
            return web.json_response({"error": "Ovozni tanib bo'lmadi, qayta urinib ko'ring",
                                      "detail": f"{type(e).__name__}: {str(e)[:200]}"}, status=502)
        return web.json_response({"text": text})

    app.router.add_post("/jamoa/api/stt", stt)


_C2L = dict(zip("абвгдеёжзийклмнопрстуфхцчшъыьэюяўқғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "x", "ts", "ch", "sh", "'", "i", "", "e", "yu", "ya", "o'", "q", "g'", "h"]))


def _cyr_to_lat(t: str) -> str:
    return "".join((_C2L.get(c.lower(), c).capitalize() if c.isupper() else _C2L.get(c, c)) for c in t)


if __name__ == "__main__":  # faqat kompyuterda sinash: python jamoa.py → http://localhost:8090/jamoa
    a = web.Application(client_max_size=25 * 1024 ** 2)
    register(a)
    web.run_app(a, port=int(os.getenv("PORT", "8090")))
