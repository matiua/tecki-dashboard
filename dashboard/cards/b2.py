"""Light kit for the chat cards in the dashboard's B2 look: system grey page, white cards, 3D icons.

The 3D icons are the same transparent WebP files the Mini App uses (copied into icons3d/). If one is
missing the card still draws, with the flat Phosphor glyph in its place.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .draw import PAD, W, Canvas, fit, font, glyph, width, wrap

PAGE = (242, 242, 247)
CARD = (255, 255, 255)
INK = (28, 28, 30)
MU = (108, 108, 112)
LINE = (229, 229, 234)
BLUE = (0, 122, 255)
BLUE_SOFT = (229, 241, 255)
RED = (255, 59, 48)
RED_SOFT = (255, 235, 234)
AMBER = (201, 124, 0)
AMBER_SOFT = (255, 243, 214)
TRACK = (229, 229, 234)
RADIUS = 44

ICONS3D = Path(__file__).with_name("icons3d")
SUBJECT_3D = (
    (r"physic", "s_physics"), (r"biolog", "s_bio"), (r"econom", "s_econ"), (r"math", "s_maths"),
    (r"chem", "s_chem"), (r"german|deutsch", "s_german"), (r"knowledge|\btok\b", "s_tok"),
    (r"pshe|wellbeing", "s_pshe"), (r"\bcore\b|\bcas\b", "s_core"), (r"eng|lang|lit", "s_english"),
    (r"football|games|rowing|gym|матч|трениров", "s_football"), (r"form|consent|бланк", "s_form"),
    (r"deadline|due|сдать|срок", "x_week"),
)


def subject_3d(title: str) -> str:
    low = (title or "").lower()
    return next((name for pattern, name in SUBJECT_3D if re.search(pattern, low)), "s_event")


def weather_3d(code: int, night: bool = False) -> str:
    if code <= 1:
        return "w_moon" if night else "w_sun"
    if code >= 51:
        return "w_rain"
    return "w_cloud"


@lru_cache(maxsize=64)
def _icon(name: str, size: int, fade: float) -> Image.Image | None:
    path = ICONS3D / f"{name}.webp"
    if not path.is_file():
        return None
    img = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    if fade < 1:
        img.putalpha(img.getchannel("A").point(lambda a: int(a * fade)))
    return img


def icon3d(c: Canvas, name: str, cx: int, cy: int, size: int, fallback: str = "star", fade: float = 1.0) -> None:
    """A 3D icon centred on (cx, cy); the flat glyph if the file is missing."""
    img = _icon(name, size, fade)
    if img is None:
        glyph(c.d, fallback, (cx, cy), int(size * 0.7), MU)
        return
    c.img.paste(img, (cx - size // 2, cy - size // 2), img)


def new(height: int) -> Canvas:
    return Canvas.new(height, bg=PAGE)


def surface(c: Canvas, box: tuple[int, int, int, int], radius: int = RADIUS, fill: tuple[int, int, int] = CARD) -> None:
    """A white card with a soft shadow, like the Mini App's cards."""
    x0, y0, x1, y1 = box
    pad = 40
    shadow = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + 10, pad + x1 - x0, pad + y1 - y0 + 10), radius, fill=26)
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    c.img.paste(Image.new("RGB", shadow.size, (0, 0, 0)), (x0 - pad, y0 - pad), shadow)
    c.d.rounded_rectangle(box, radius, fill=fill)


def header(c: Canvas, kicker: str, title: str, sub: str, icon: str, *, extra: str = "", title_size: int = 104) -> None:
    """Kicker, big title and a grey line under it on the left; the big 3D icon on the right."""
    icon_size = 230
    text_w = W - 2 * PAD - icon_size + 20
    icon3d(c, icon, W - PAD - icon_size // 2 + 10, c.y + icon_size // 2 - 6, icon_size)
    if extra:
        c.text((W - PAD - icon_size // 2 + 10, c.y + icon_size + 4), extra, font("semi", 38), INK, anchor="ma")
    c.text((PAD, c.y), kicker, font("semi", 34), MU)
    c.y += 56
    size = next((n for n in range(title_size, 60, -4) if width(title, font("heavy", n)) <= text_w), 60)
    c.text((PAD, c.y), fit(title, font("heavy", size), text_w), font("heavy", size), INK)
    c.y += int(size * 1.18)
    for line in wrap(sub, font("regular", 38), text_w, 3):
        c.text((PAD, c.y), line, font("regular", 38), MU)
        c.y += 50
    c.y = max(c.y, PAD + icon_size + (60 if extra else 0)) + 36


def section(c: Canvas, title: str) -> None:
    c.text((PAD + 8, c.y), title, font("semi", 36), MU)
    c.y += 58


def finish(c: Canvas, height: int, note: str = "") -> bytes:
    img = c.img.crop((0, 0, W, height))
    out = Canvas(img, ImageDraw.Draw(img), c.y)
    if note:
        out.text((W // 2, height - 44), note, font("medium", 27), MU, anchor="ms")
    return out.finish()
