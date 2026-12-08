"""Designed text cards and AI scene frames, drawn in the app's brand color.

A card sits in the same area as a screenshot card (y 140-1400) so the caption under it
stays in one place for every beat.
"""
import colorsys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from agent.models import Card

W, H = 1080, 1920
FONT = Path("assets/fonts/Pretendard-Bold.otf")
PANEL = (90, 160, 990, 1380)  # left, top, right, bottom
PAD = 70
INK = (30, 32, 38)
DEFAULT_BRAND = (52, 96, 210)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size) if FONT.exists() else ImageFont.load_default(size)


def brand_color(icon: Image.Image | None) -> tuple[int, int, int]:
    """The icon's most common saturated color, or a calm blue."""
    if icon is None:
        return DEFAULT_BRAND
    small = icon.convert("RGB").resize((48, 48))
    counts: dict[tuple[int, int, int], int] = {}
    for r, g, b in (small.getpixel((x, y)) for y in range(48) for x in range(48)):
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.35 and 0.3 < v < 0.97:
            key = (r // 24 * 24 + 12, g // 24 * 24 + 12, b // 24 * 24 + 12)
            counts[key] = counts.get(key, 0) + 1
    return max(counts, key=counts.get) if counts else DEFAULT_BRAND


def _darker(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(max(0, int(v * k)) for v in c)


def _tint(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(int(v + (255 - v) * k) for v in c)


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """Greedy wrap on spaces; a word longer than the line is split by character."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if f.getlength(trial) <= max_w:
            line = trial
            continue
        if line:
            lines.append(line)
        line = ""
        for ch in word:
            if f.getlength(line + ch) > max_w and line:
                lines.append(line)
                line = ""
            line += ch
    if line:
        lines.append(line)
    return lines or [""]


def fit_text(text: str, size: int, max_w: int, max_lines: int, min_size: int = 40):
    """Largest font size (down to min_size) whose wrapped lines fit."""
    while True:
        f = font(size)
        lines = wrap(text, f, max_w)
        if len(lines) <= max_lines or size <= min_size:
            return f, lines[:max_lines]
        size -= 4


def _draw_lines(draw, lines, f, x, y, fill, anchor="la", gap=1.25) -> int:
    step = int(f.size * gap)
    for i, ln in enumerate(lines):
        draw.text((x, y + i * step), ln, font=f, fill=fill, anchor=anchor)
    return y + len(lines) * step


def _background(brand: tuple[int, int, int]) -> Image.Image:
    top, bottom = _darker(brand, 0.95), _darker(brand, 0.55)
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return bg


def _panel(canvas: Image.Image) -> None:
    l, t, r, b = PANEL
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((l, t + 24, r, b + 24), 56, fill=(0, 0, 0, 110))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(28)))
    ImageDraw.Draw(canvas).rounded_rectangle(PANEL, 56, fill=(255, 255, 255, 255))


def card_frame(card: Card, brand: tuple[int, int, int]) -> Image.Image:
    canvas = _background(brand).convert("RGBA")
    _panel(canvas)
    d = ImageDraw.Draw(canvas)
    l, t, r, b = PANEL
    inner_w = r - l - 2 * PAD
    x, y = l + PAD, t + PAD
    items = [i for i in card.items if i.strip()]

    if card.style == "statement" or not items:
        f, lines = fit_text(card.title, 104, inner_w, 5)
        block = len(lines) * int(f.size * 1.25)
        _draw_lines(d, lines, f, W // 2, (t + b) // 2 - block // 2, INK, anchor="ma")
        d.rounded_rectangle((W // 2 - 60, b - 120, W // 2 + 60, b - 108), 6, fill=brand)
        return canvas.convert("RGB")

    f, lines = fit_text(card.title, 76, inner_w, 3)
    y = _draw_lines(d, lines, f, x, y, INK) + 50

    if card.style == "list":
        items = items[:4]
        row_h = min(240, (b - PAD - y) // max(len(items), 1))
        y += 20
        for k, item in enumerate(items):
            cy = y + k * row_h
            d.ellipse((x, cy + 6, x + 72, cy + 78), fill=brand)
            d.line([(x + 18, cy + 42), (x + 32, cy + 58), (x + 56, cy + 26)], fill="white", width=9)
            fi, il = fit_text(item, 68, inner_w - 104, 2, 44)
            _draw_lines(d, il, fi, x + 104, cy + 4, INK)
            if k < len(items) - 1:
                d.line([(x, cy + row_h - 30), (r - PAD, cy + row_h - 30)], fill=(232, 232, 238), width=3)
        return canvas.convert("RGB")

    if card.style in ("compare", "quiz"):
        a, b_text = (items + ["", ""])[:2]
        labels = ("전", "후") if card.style == "compare" else ("A", "B")
        fills = ((238, 238, 242), _tint(brand, 0.82)) if card.style == "compare" \
            else (_tint(brand, 0.85), _tint(brand, 0.85))
        box_h = (b - PAD - y - 40) // 2
        for k, (label, text) in enumerate(zip(labels, (a, b_text))):
            top = y + k * (box_h + 40)
            d.rounded_rectangle((x, top, r - PAD, top + box_h), 40, fill=fills[k])
            badge = brand if (card.style == "quiz" or k == 1) else (150, 150, 160)
            d.ellipse((x + 36, top + 36, x + 136, top + 136), fill=badge)
            d.text((x + 86, top + 86), label, font=font(56), fill="white", anchor="mm")
            ft, tl = fit_text(text, 70, inner_w - 200, 3, 44)
            block = len(tl) * int(ft.size * 1.25)
            _draw_lines(d, tl, ft, x + 170, top + box_h // 2 - block // 2, INK)
        return canvas.convert("RGB")

    raise ValueError(f"unknown card style: {card.style}")


def _cover(img: Image.Image) -> Image.Image:
    scale = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((left, top, left + W, top + H))


def scene_frame(photo: Image.Image, darken: float = 0.0) -> Image.Image:
    """Full-bleed photo with a dark fade at the bottom so the caption reads on any picture."""
    base = _cover(photo.convert("RGB"))
    if darken:
        base = Image.blend(base, Image.new("RGB", (W, H), "black"), darken)
    fade = Image.new("L", (1, H))
    for y in range(H):
        fade.putpixel((0, y), int(200 * max(0.0, (y - H * 0.55) / (H * 0.45))))
    shade = Image.new("RGB", (W, H), "black")
    return Image.composite(shade, base, fade.resize((W, H)))
