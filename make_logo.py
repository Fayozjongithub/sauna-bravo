"""Bot avatari (assets/logo.jpg, 640x640) va tavsif rasmi (assets/description.jpg, 640x360)."""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

out = Path(__file__).with_name("assets")
fonts = Path("C:/Windows/Fonts")
random.seed(3)

S = 640
img = Image.new("RGB", (S, S))
d = ImageDraw.Draw(img)
# iliq radial fon
for r in range(S, 0, -4):
    t = r / S
    col = (int(60 + 150 * (1 - t) ** 1.5), int(28 + 90 * (1 - t) ** 1.7), int(14 + 40 * (1 - t) ** 2))
    d.ellipse([S / 2 - r, S / 2 - r * 0.95 + 40, S / 2 + r, S / 2 + r * 0.95 + 40], fill=col)
img = img.filter(ImageFilter.GaussianBlur(6))

# bug' chiziqlari
steam = Image.new("RGBA", (S, S), (0, 0, 0, 0))
sd = ImageDraw.Draw(steam)
for i, x0 in enumerate([250, 320, 390]):
    pts = [(x0 + 18 * math.sin(y / 28 + i), y) for y in range(250, 95, -4)]
    sd.line(pts, fill=(255, 235, 210, 210), width=9, joint="curve")
steam = steam.filter(ImageFilter.GaussianBlur(2.5))
img.paste(steam, (0, 0), steam)

d = ImageDraw.Draw(img)
big = ImageFont.truetype(str(fonts / "georgiab.ttf"), 210)
word = ImageFont.truetype(str(fonts / "georgiab.ttf"), 64)
small = ImageFont.truetype(str(fonts / "georgiai.ttf"), 38)


def center(text, font, y, fill):
    w = d.textbbox((0, 0), text, font=font)[2]
    d.text(((S - w) / 2 + 3, y + 4), text, font=font, fill=(30, 12, 4))
    d.text(((S - w) / 2, y), text, font=font, fill=fill)


center("B", big, 230, (255, 226, 190))
center("BRAVO", word, 455, (255, 232, 200))
center("sauna · basseyn", small, 530, (255, 195, 135))
# basseyn to'lqini
for k in range(2):
    y0 = 588 + k * 11  # Telegram avatarni doira qilib kesadi — to'lqin doira ichida qoladi
    d.line([(x, y0 + 4 * math.sin(x / 20)) for x in range(230, 411, 4)], fill=(120, 200, 230), width=3)
img.save(out / "logo.jpg", quality=92)

# tavsif rasmi — xush kelibsiz banneridan
banner = Image.open(out / "welcome.jpg").resize((640, 360), Image.LANCZOS)
banner.save(out / "description.jpg", quality=92)
print("saved logo.jpg, description.jpg")
