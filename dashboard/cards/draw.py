"""Drawing kit for the chat cards: the dashboard's tide-table look (chalk, North Sea, buoy yellow).

Cards are PNG pictures the bot sends instead of long text. Everything is drawn with Pillow and the
one bundled variable font, Commissioner (SIL OFL): flared like old seaside signs in headings, plain in text.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).with_name("fonts")
W = 1080
PAD = 72

CHALK = (243, 245, 242)
SEA = (14, 42, 51)
TIDE = (31, 110, 120)
FOAM = (214, 230, 229)
BUOY = (244, 197, 61)
FLAG = (210, 64, 47)
KELP = (47, 125, 85)
HINT = (104, 122, 127)
RULE = (214, 221, 219)

Color = tuple[int, int, int]

FAMILY = "Commissioner.ttf"
# face -> (weight, flare, volume); "italic" is the softer voice for remarks, not a real italic
_FACES = {
    "regular": (400, 0, 0),
    "medium": (500, 0, 0),
    "bold": (700, 60, 30),
    "black": (800, 100, 40),
    "italic": (500, 25, 70),
    "semi": (600, 0, 0),  # the B2 cards: plain, iOS-like weights without the seaside flare
    "heavy": (760, 0, 0),
}


@lru_cache(maxsize=64)
def font(face: str, size: int) -> ImageFont.FreeTypeFont:
    weight, flare, volume = _FACES[face]
    f = ImageFont.truetype(str(FONTS / FAMILY), size)
    f.set_variation_by_axes([weight, 0, flare, volume])  # axes: Weight, Slant, Flare, Volume
    return f


def width(text: str, f: ImageFont.FreeTypeFont) -> int:
    return int(f.getlength(text))


def fit(text: str, f: ImageFont.FreeTypeFont, max_w: int) -> str:
    """The text, cut with an ellipsis so it fits max_w."""
    if width(text, f) <= max_w:
        return text
    while text and width(text + "…", f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 2) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        probe = f"{line} {word}".strip()
        if width(probe, f) <= max_w or not line:
            line = probe
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit(lines[-1] + " …", f, max_w)
    return [fit(x, f, max_w) for x in lines]


@dataclass
class Canvas:
    """A card being drawn. `y` is the pen: the top of the next block."""

    img: Image.Image
    d: ImageDraw.ImageDraw
    y: int = PAD

    @classmethod
    def new(cls, height: int, bg: Color = CHALK) -> Canvas:
        img = Image.new("RGB", (W, height), bg)
        return cls(img, ImageDraw.Draw(img))

    def text(self, xy: tuple[int, int], text: str, f: ImageFont.FreeTypeFont, fill: Color = SEA, anchor: str = "la") -> None:
        self.d.text(xy, text, font=f, fill=fill, anchor=anchor)

    def header(self, kicker: str, title: str, sub: str = "", title_size: int = 128) -> None:
        """Small line, a huge title, an italic remark under it."""
        self.text((PAD, self.y), kicker, font("medium", 34), HINT)
        self.y += 58
        big = font("black", title_size)
        self.text((PAD, self.y), fit(title, big, W - 2 * PAD), big)
        self.y += int(title_size * 1.1)
        if sub:
            for line in wrap(sub, font("italic", 42), W - 2 * PAD, 2):
                self.text((PAD, self.y), line, font("italic", 42), TIDE)
                self.y += 54
        self.y += 26

    def rule(self) -> None:
        self.d.line((PAD, self.y, W - PAD, self.y), fill=RULE, width=3)
        self.y += 3

    def finish(self, note: str = "") -> bytes:
        """Put the source note in a quiet footer shared by all Telegram cards."""
        h = self.img.height
        if note:
            self.d.line((PAD, h - 76, W - PAD, h - 76), fill=RULE, width=2)
            self.text((PAD, h - 30), note, font("medium", 27), HINT, anchor="ls")
        out = io.BytesIO()
        self.img.save(out, "PNG", optimize=True)
        return out.getvalue()


def dashed_round(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], color: Color, dash: int = 12) -> None:
    """A dashed outline (free periods)."""
    x0, y0, x1, y1 = box
    for x in range(x0, x1, dash * 2):
        d.line((x, y0, min(x + dash, x1), y0), fill=color, width=3)
        d.line((x, y1, min(x + dash, x1), y1), fill=color, width=3)
    for y in range(y0, y1, dash * 2):
        d.line((x0, y, x0, min(y + dash, y1)), fill=color, width=3)
        d.line((x1, y, x1, min(y + dash, y1)), fill=color, width=3)


# --- icons (Phosphor, fill weight, as a font) and the illustrated header ---------------------------

ICONS = {
    "atom": "", "leaf": "", "chart": "", "calculator": "", "translate": "",
    "book": "", "brain": "", "ball": "", "users": "", "heart": "",
    "sun": "", "cloud": "", "cloud-sun": "", "cloud-rain": "", "cloud-snow": "",
    "cloud-fog": "", "cloud-lightning": "", "wind": "", "drop": "", "umbrella": "",
    "hourglass": "", "flag": "", "bell": "", "alarm": "", "star": "",
    "calendar": "", "train": "", "coffee": "", "moon": "", "cap": "",
    "clock": "", "pin": "", "check": "", "warning": "", "run": "",
    "thermometer": "",
}


@lru_cache(maxsize=32)
def _icon_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / "Phosphor-Fill.ttf"), size)


def glyph(d: ImageDraw.ImageDraw, name: str, xy: tuple[float, float], size: int, fill: Color, anchor: str = "mm") -> None:
    d.text(xy, ICONS[name], font=_icon_font(size), fill=fill, anchor=anchor)


def badge(d: ImageDraw.ImageDraw, name: str, cx: int, cy: int, r: int, bg: Color, fg: Color) -> None:
    """An icon in a round chip."""
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    glyph(d, name, (cx, cy), int(r * 1.15), fg)


def weather_glyph(code: int, night: bool = False) -> tuple[str, Color]:
    """Icon name and its colour for a WMO code."""
    if code == 0:
        return ("moon", BUOY) if night else ("sun", BUOY)
    if code in (1, 2):
        return ("cloud-sun", TIDE)
    if code in (45, 48):
        return ("cloud-fog", HINT)
    if 71 <= code <= 77 or code in (85, 86):
        return ("cloud-snow", TIDE)
    if code >= 95:
        return ("cloud-lightning", SEA)
    if code >= 51:
        return ("cloud-rain", TIDE)
    return ("cloud", SEA)


ART = Path(__file__).with_name("art")


def scene(code: int, night: bool) -> str:
    """Which header illustration fits the weather."""
    if code >= 95:
        return "storm"
    if night:
        return "night"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 51:
        return "rain"
    if code >= 2:
        return "cloudy"
    return "clear"


def paste_art(c: Canvas, name: str, height: int) -> bool:
    """The seaside weather picture across the top of the card, cropped from the bottom up."""
    path = ART / f"{name}.jpg"
    if not path.is_file():
        return False
    art = Image.open(path).convert("RGB")
    scale = W / art.width
    art = art.resize((W, round(art.height * scale)), Image.LANCZOS)
    top = max(0, art.height - height)
    c.img.paste(art.crop((0, top, W, top + height)), (0, 0))
    return True
