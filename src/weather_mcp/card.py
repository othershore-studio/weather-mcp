"""Render a weather card PNG (the human-facing image). The card is the *image* half of the tool result;
the structured data is the *text* half the LLM reasons over. Bytes go to an out-of-band capability link,
never base64 in context.

No bundled assets: the text font is a system TrueType font with full Latin coverage (DejaVu Sans, which
the Docker image installs; Segoe UI / Arial / Helvetica elsewhere; or `WEATHER_CARD_FONT`), because
Pillow's built-in font has no accented letters and drew "Autónoma" with a missing-glyph box. The built-in
font is only the last resort. Icons are drawn from primitives at 2x and downsampled, so edges are smooth."""

from __future__ import annotations

import datetime
import io
import math
import os
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .textcard import _compass, _round, place_variants

W, H = 820, 420
PAD = 28
S = 2                     # supersampling factor: draw at 2x, downsample once at the end

BG_DAY = (36, 48, 66)
BG_NIGHT = (20, 26, 40)
FG = (236, 240, 248)
MUTED = (150, 162, 182)
RULE = (60, 72, 92)
SUN = (250, 204, 86)
MOON = (226, 232, 244)
CLOUD = (200, 208, 222)
CLOUD_LIGHT = (150, 186, 236)   # the softer cloud of "partly" / fog
RAIN = (96, 150, 224)
SNOW = (226, 236, 250)
BOLT = (250, 204, 86)

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",          # Debian/Ubuntu (Docker image)
    "/usr/share/fonts/TTF/DejaVuSans.ttf",                      # Arch
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",        # Fedora
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",             # macOS
    "/System/Library/Fonts/Helvetica.ttc",
)


@lru_cache(maxsize=None)
def _font_path() -> str | None:
    for p in (os.environ.get("WEATHER_CARD_FONT"), *FONT_CANDIDATES):
        if p and os.path.isfile(p):
            return p
    return None


@lru_cache(maxsize=None)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """`size` in card pixels; the font is loaded at the supersampled size."""
    path = _font_path()
    if path:
        return ImageFont.truetype(path, size * S)
    return ImageFont.load_default(size=size * S)   # ASCII-only fallback


def _deg(v: Any) -> str:
    return "--" if v is None else str(_round(v))


def _amount(v: Any, unit: str) -> str:
    if v is None:
        return f"-- {unit}"
    if unit == "in":
        return f"{v:.2f} in"
    return f"{v:.1f} {unit}" if v < 10 else f"{_round(v)} {unit}"


class _Canvas:
    """Draws in card pixels on a 2x image, so callers never multiply by S."""

    def __init__(self, bg: tuple[int, int, int]) -> None:
        self.bg = bg
        self.img = Image.new("RGB", (W * S, H * S), bg)
        self.d = ImageDraw.Draw(self.img)

    def text(self, xy: tuple[float, float], s: str, size: int, fill, anchor: str = "la") -> None:
        self.d.text((xy[0] * S, xy[1] * S), s, font=_font(size), fill=fill, anchor=anchor)

    def cap(self, size: int) -> float:
        """Height of a digit above the baseline, measured from the font in use (fonts differ a lot)."""
        box = _font(size).getbbox("0", anchor="ls")
        return -box[1] / S

    def descent(self, size: int) -> float:
        return _font(size).getbbox("gjpqy", anchor="ls")[3] / S

    def width(self, s: str, size: int) -> float:
        return self.d.textlength(s, font=_font(size)) / S

    def circle(self, cx: float, cy: float, r: float, fill) -> None:
        self.d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=fill)

    def rrect(self, box: tuple[float, float, float, float], radius: float, fill) -> None:
        self.d.rounded_rectangle([v * S for v in box], radius=radius * S, fill=fill)

    def line(self, pts: list[tuple[float, float]], fill, width: float) -> None:
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, round(width * S)), joint="curve")

    def polygon(self, pts: list[tuple[float, float]], fill) -> None:
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)

    def png(self) -> bytes:
        buf = io.BytesIO()
        self.img.resize((W, H), Image.LANCZOS).save(buf, format="PNG")
        return buf.getvalue()


# --- icons: every shape is proportional to r, so the big and small icons match -------------------------
# A glyph spans roughly cx±r horizontally and cy-r..cy+r vertically.

def _cloud(c: _Canvas, cx: float, cy: float, r: float, fill) -> None:
    """Flat base + three UNEQUAL puffs (one big, two small, off-centre). Two equal round lobes side by side
    read as something else entirely; the asymmetry is what makes it a cloud."""
    c.rrect((cx - r, cy - 0.05 * r, cx + r, cy + 0.5 * r), 0.27 * r, fill)
    c.circle(cx - 0.5 * r, cy + 0.02 * r, 0.36 * r, fill)
    c.circle(cx + 0.08 * r, cy - 0.22 * r, 0.52 * r, fill)
    c.circle(cx + 0.62 * r, cy + 0.08 * r, 0.3 * r, fill)


def _sun(c: _Canvas, cx: float, cy: float, r: float) -> None:
    c.circle(cx, cy, 0.5 * r, SUN)
    for a in range(0, 360, 45):
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        c.line([(cx + dx * 0.7 * r, cy + dy * 0.7 * r), (cx + dx * 0.95 * r, cy + dy * 0.95 * r)],
               SUN, 0.1 * r)


def _moon(c: _Canvas, cx: float, cy: float, r: float) -> None:
    c.circle(cx, cy, 0.6 * r, MOON)
    c.circle(cx + 0.32 * r, cy - 0.22 * r, 0.5 * r, c.bg)   # bite out of the disc -> crescent


def _icon(c: _Canvas, kind: str, cx: float, cy: float, r: float, night: bool = False) -> None:
    if kind == "clear":
        (_moon if night else _sun)(c, cx, cy, r)
        return
    if kind == "partly":
        (_moon if night else _sun)(c, cx + 0.38 * r, cy - 0.38 * r, 0.62 * r)
        _cloud(c, cx - 0.12 * r, cy + 0.18 * r, 0.78 * r, CLOUD_LIGHT)
        return
    if kind == "fog":
        for i, (x0, x1) in enumerate(((-0.9, 0.7), (-0.7, 0.9), (-0.9, 0.5))):
            y = cy + (i - 1) * 0.38 * r
            c.line([(cx + x0 * r, y), (cx + x1 * r, y)], CLOUD_LIGHT, 0.16 * r)
        return
    # Everything else is a cloud, raised to leave room for what falls out of it.
    precip = kind in ("drizzle", "rain", "snow", "storm")
    ccy = cy - 0.3 * r if precip else cy
    _cloud(c, cx, ccy, r, CLOUD)
    top, bottom = ccy + 0.68 * r, cy + r      # below the cloud's base, inside the glyph box
    if kind == "rain":
        for i in (-1, 0, 1):
            x = cx + i * 0.42 * r
            c.line([(x + 0.08 * r, top), (x - 0.08 * r, bottom)], RAIN, 0.11 * r)
    elif kind == "drizzle":
        for i in (-1, 0, 1):
            x = cx + i * 0.42 * r
            c.circle(x, (top + bottom) / 2, 0.07 * r, RAIN)
    elif kind == "snow":
        for i in (-1, 0, 1):
            x, y, a = cx + i * 0.42 * r, (top + bottom) / 2, 0.13 * r
            for dx, dy in ((a, 0), (a * 0.5, a * 0.87), (a * 0.5, -a * 0.87)):
                c.line([(x - dx, y - dy), (x + dx, y + dy)], SNOW, 0.05 * r)
    elif kind == "storm":
        h = bottom - top + 0.2 * r
        x0, y0, k = cx, top - 0.18 * r, 1.5 * r    # k: horizontal scale of the zigzag
        c.polygon([(x0 + 0.1 * k, y0), (x0 - 0.16 * k, y0 + 0.56 * h), (x0 + 0.01 * k, y0 + 0.56 * h),
                   (x0 - 0.1 * k, y0 + h), (x0 + 0.2 * k, y0 + 0.4 * h), (x0 + 0.03 * k, y0 + 0.4 * h),
                   (x0 + 0.2 * k, y0)], BOLT)


# --- layout -----------------------------------------------------------------------------------------------

def _fit_place(c: _Canvas, place: str, max_w: float) -> tuple[str, int]:
    """Largest size that fits; if even the smallest doesn't, drop the middle parts ("Buenos Aires,
    Ciudad Autónoma de Buenos Aires, Argentina" -> "Buenos Aires, Argentina"), then truncate. The full
    place is always in the data; this only shapes the picture."""
    tries = place_variants(place)
    for text in tries:
        for size in (34, 30, 27):
            if c.width(text, size) <= max_w:
                return text, size
    text = tries[-1]
    while text and c.width(text + "…", 27) > max_w:
        text = text[:-1]
    return text.rstrip() + "…", 27


def _day_label(date: str | None, today: str | None) -> str:
    if not date:
        return ""
    if today and date[:10] == today[:10]:
        return "Today"
    try:
        return datetime.date.fromisoformat(date[:10]).strftime("%a %d")
    except ValueError:
        return date[5:10]


def render_card(place: str, data: dict[str, Any]) -> bytes:
    cur = data["current"]
    daily = (data.get("daily") or [])[:5]
    u = data["units"]
    tu, wu, pu = u["temperature"], u["wind_speed"], u["precipitation"]
    night = not cur.get("is_day", True)
    c = _Canvas(BG_NIGHT if night else BG_DAY)

    icon_r = 56
    icon_cx = W - PAD - icon_r - 8
    text_w = icon_cx - icon_r - 24 - PAD        # header text never runs under the icon

    # The header is laid out on BASELINES with measured font heights, so the gaps stay the same whichever
    # system font is found (DejaVu is taller and wider than Segoe UI; fixed offsets crowded "26°C" against
    # the condition line).
    name, size = _fit_place(c, place, text_w)
    y = PAD + c.cap(size)
    c.text((PAD, y), name, size, FG, anchor="ls")
    y += c.descent(size) + 8 + c.cap(22)
    c.text((PAD, y), cur.get("condition", ""), 22, MUTED, anchor="ls")
    y += c.descent(22) + 36 + c.cap(80)
    temp = cur.get("temperature")
    c.text((PAD - 4, y), f"{_deg(temp)}{tu}" if temp is not None else "--", 80, FG, anchor="ls")
    _icon(c, cur.get("icon", "cloud"), icon_cx, PAD + 112, icon_r, night=night)

    bits = []
    if cur.get("apparent_temperature") is not None:
        bits.append(f"Feels {_deg(cur['apparent_temperature'])}{tu}")
    if cur.get("humidity") is not None:
        bits.append(f"Humidity {cur['humidity']}%")
    if cur.get("wind_speed") is not None:
        bits.append(f"Wind {_round(cur['wind_speed'])} {wu} {_compass(cur.get('wind_direction'))}".rstrip())
    if cur.get("precipitation") is not None:
        bits.append(f"Rain {_amount(cur['precipitation'], pu)}")
    details = "    ".join(bits)
    dsize = next((s for s in (19, 18, 17, 16, 15) if c.width(details, s) <= W - 2 * PAD), 15)
    y += 38 + c.cap(dsize)
    c.text((PAD, y), details, dsize, MUTED, anchor="ls")

    if daily:
        y0 = y + c.descent(dsize) + 22
        c.line([(PAD, y0), (W - PAD, y0)], RULE, 1)
        col_w = (W - 2 * PAD) / len(daily)
        today = (cur.get("time") or "")[:10] or None
        for i, day in enumerate(daily):
            cx = PAD + col_w * i + col_w / 2
            c.text((cx, y0 + 14), _day_label(day.get("date"), today), 17, MUTED, anchor="ma")
            _icon(c, day.get("icon", "cloud"), cx, y0 + 66, 26)
            c.text((cx, y0 + 100), f"{_deg(day.get('temp_max'))}° / {_deg(day.get('temp_min'))}°", 19, FG,
                   anchor="ma")
            prob = day.get("precipitation_probability_max")
            rain = f"{_deg(prob)}% · {_amount(day.get('precipitation_sum'), pu)}"
            c.text((cx, y0 + 128), rain, 15, MUTED, anchor="ma")

    return c.png()
