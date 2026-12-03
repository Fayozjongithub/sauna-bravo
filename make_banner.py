"""Xush kelibsiz rasmini yaratadi: assets/welcome.jpg (issiq yog'och, bug', sokin nur)."""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
random.seed(7)
out = Path(__file__).with_name("assets")
out.mkdir(exist_ok=True)

# 1) yog'och taxtalar
img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)
plank = 64
for i, y in enumerate(range(0, H, plank)):
    base = (92, 52, 28) if i % 2 else (104, 60, 32)
    for yy in range(y, min(y + plank, H)):
        t = (yy - y) / plank
        shade = 1 - 0.18 * abs(t - 0.5) * 2
        d.line([(0, yy), (W, yy)], fill=tuple(int(c * shade) for c in base))
    # yog'och tolalari
    for _ in range(14):
        gy = y + random.randint(6, plank - 6)
        amp, ph = random.uniform(1, 3), random.uniform(0, 6)
        col = tuple(max(0, c - random.randint(14, 26)) for c in base)
        pts = [(x, gy + amp * math.sin(x / random.uniform(60, 140) + ph)) for x in range(0, W + 20, 20)]
        d.line(pts, fill=col, width=1)
    d.line([(0, y), (W, y)], fill=(40, 20, 10), width=3)
img = img.filter(ImageFilter.GaussianBlur(0.8))

# 2) issiq nur (pech yonidan)
glow = Image.new("L", (W, H), 0)
gd = ImageDraw.Draw(glow)
for r in range(520, 0, -8):
    gd.ellipse([W * 0.5 - r * 1.4, H * 0.62 - r, W * 0.5 + r * 1.4, H * 0.62 + r], fill=int(190 * (1 - r / 520) ** 1.6))
glow = glow.filter(ImageFilter.GaussianBlur(40))
img = Image.composite(Image.new("RGB", (W, H), (255, 170, 90)), img, glow)

# 3) bug'
steam = Image.new("L", (W, H), 0)
sd = ImageDraw.Draw(steam)
for _ in range(55):
    x, y = random.randint(0, W), random.randint(int(H * 0.15), H)
    r = random.randint(40, 140)
    sd.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=random.randint(18, 48))
steam = steam.filter(ImageFilter.GaussianBlur(38))
img = Image.composite(Image.new("RGB", (W, H), (255, 236, 215)), img, steam)

# 4) chetlarini qoraytirish (vinyetka)
vig = Image.new("L", (W, H), 0)
vd = ImageDraw.Draw(vig)
for i in range(60):
    vd.rectangle([i * 6, i * 4, W - i * 6, H - i * 4], outline=int(160 * (1 - i / 60) ** 2), width=7)
vig = vig.filter(ImageFilter.GaussianBlur(30))
img = Image.composite(Image.new("RGB", (W, H), (20, 10, 5)), img, vig)

# 5) yozuv
d = ImageDraw.Draw(img)
fonts = Path("C:/Windows/Fonts")
title = ImageFont.truetype(str(fonts / "georgiab.ttf"), 112)
sub = ImageFont.truetype(str(fonts / "georgiai.ttf"), 36)
small = ImageFont.truetype(str(fonts / "segoeuil.ttf"), 26)


def center(text, font, y, fill, shadow=True):
    w = d.textbbox((0, 0), text, font=font)[2]
    x = (W - w) / 2
    if shadow:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + 3, y + 5), text, font=font, fill=(0, 0, 0, 170))
        img.paste(sh.filter(ImageFilter.GaussianBlur(6)), (0, 0), sh.filter(ImageFilter.GaussianBlur(6)))
    d.text((x, y), text, font=font, fill=fill)


center("B R A V O", title, 210, (255, 232, 200))
center("S A U N A", sub, 350, (255, 200, 140))
d.line([(W / 2 - 120, 418), (W / 2 + 120, 418)], fill=(255, 200, 140), width=2)
center("issiq sauna  ·  salqin basseyn  ·  sokin dam olish", small, 440, (255, 225, 195))

img.save(out / "welcome.jpg", quality=90)
print("saved", out / "welcome.jpg")
