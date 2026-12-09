"""Build the HTML page for a storyboard: one <section> per scene, brand color in --brand."""
import colorsys
import html
import re
import shutil
from pathlib import Path
from typing import Literal

from PIL import Image

from agent.models import AppProfile, Scene, Storyboard

TEMPLATES = Path(__file__).parent / "templates"
FONT = Path("assets/fonts/Pretendard-Bold.otf").resolve()
DEFAULT_BRAND = (52, 96, 210)
MIN_CROP_WIDTH = 900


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


def screens_folder(app: AppProfile) -> Path | None:
    for sc in app.scenarios:
        if sc.kind == "screens" and sc.file:
            return Path(sc.file)
    return None


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text)


def _on_screen_text(s: Scene) -> str:
    parts = [s.kicker, s.title, s.body, s.number, s.bad, s.good]
    parts += [c for r in s.rows for c in r] + [b.text for b in s.bubbles]
    return "".join(parts)


def needs_subtitle(s: Scene) -> bool:
    """Show the spoken line only when it says something the screen text does not."""
    spoken = _norm(s.spoken)
    return bool(spoken) and spoken != _norm(s.title) and spoken not in _norm(_on_screen_text(s))


def _crop(app: AppProfile, s: Scene, i: int, asset_dir: Path) -> str:
    folder = screens_folder(app)
    crop = None
    for sc in app.scenarios:
        for scr in sc.screens:
            if scr.file == s.screen:
                crop = next((c for c in scr.crops if c.name == s.crop), None)
    if folder is None or crop is None:
        raise ValueError(f"scene {i}: crop {s.screen}#{s.crop} not found")
    img = Image.open(folder / s.screen).convert("RGB").crop((crop.x, crop.y, crop.x + crop.w, crop.y + crop.h))
    if img.width < MIN_CROP_WIDTH:
        k = MIN_CROP_WIDTH / img.width
        img = img.resize((MIN_CROP_WIDTH, round(img.height * k)), Image.LANCZOS)
    name = f"crop-{i}.png"
    img.save(asset_dir / name)
    return name


def _ln(tag: str, cls: str, text: str, fit: str | None = None) -> str:
    fit_attr = f' data-fit="{fit}"' if fit else ""
    return f'<{tag} class="ln {cls}"{fit_attr}>{_e(text)}</{tag}>' if text else ""


def _body(s: Scene, i: int, app: AppProfile, asset_dir: Path, icon: str | None) -> str:
    t = s.template
    if t == "title":
        return (_ln("div", "kicker", s.kicker, "kicker") + _ln("h1", "hero", s.title, "title")
                + '<div class="ln bar"></div>')
    if t == "point":
        return (f'<div class="ln badge">{_e(s.number)}</div>' if s.number else "") + \
            _ln("h2", "head", s.title, "title") + _ln("p", "body", s.body, "body")
    if t == "stat":
        return _ln("div", "big", s.number, "number") + _ln("h2", "head", s.title, "title") + \
            _ln("p", "body", s.body, "body")
    if t == "dont":
        return (_ln("h2", "head", s.title, "title")
                + f'<div class="ln card bad"><span class="mark">✕</span><p data-fit="bad">{_e(s.bad)}</p></div>'
                + f'<div class="ln card good"><span class="mark">○</span><p data-fit="good">{_e(s.good)}</p></div>')
    if t == "table":
        rows = []
        for r_i, r in enumerate(s.rows):
            cells = "".join(f'<td><div class="cell" data-fit="rows">{_e(c)}</div></td>' for c in r)
            rows.append(f'<tr class="ln{" th" if r_i == 0 else ""}">{cells}</tr>')
        return _ln("h2", "head", s.title, "title") + f'<table class="grid">{"".join(rows)}</table>'
    if t == "chat":
        out = [_ln("h2", "head", s.title, "title"), '<div class="thread">']
        for b in s.bubbles:
            name = f'<span class="who">{_e(b.name)}</span>' if b.name and b.side == "left" else ""
            out.append(f'<div class="ln bubble {b.side}" data-bubble>{name}'
                       f'<p data-fit="bubbles">{_e(b.text)}</p></div>')
        return "".join(out) + "</div>"
    if t == "screen":
        img = _crop(app, s, i, asset_dir)
        return _ln("h2", "head", s.title, "title") + f'<div class="ln shot"><img src="{img}" alt=""></div>'
    if t == "cta":
        ic = f'<img class="ln icon" src="{icon}" alt="">' if icon else ""
        return ic + _ln("h2", "name", s.title, "title") + _ln("div", "pill", s.body, "body")
    if t == "source":
        return (_ln("div", "kicker", s.kicker or "출처", "kicker") + _ln("h2", "head", s.title, "title")
                + _ln("p", "body src", s.body, "body"))
    raise ValueError(f"unknown template {t}")


def build_page(sb: Storyboard, app: AppProfile, starts: list[float], total: float,
               mode: Literal["reel", "carousel"], asset_dir: Path) -> str:
    asset_dir.mkdir(parents=True, exist_ok=True)
    folder = screens_folder(app)
    icon_path = folder / "icon.png" if folder else None
    icon = None
    if icon_path and icon_path.exists():
        shutil.copy(icon_path, asset_dir / "icon.png")
        icon = "icon.png"
    r, g, b = brand_color(Image.open(icon_path) if icon else None)
    font = asset_dir / FONT.name
    if FONT.exists() and not font.exists():
        shutil.copy(FONT, font)

    slides = [i for i, s in enumerate(sb.scenes) if s.in_carousel]
    sections = []
    for i, s in enumerate(sb.scenes):
        end = starts[i + 1] if i + 1 < len(starts) else total
        sub = (f'<div class="subtitle" data-fit="spoken">{_e(s.spoken)}</div>'
               if mode == "reel" and needs_subtitle(s) else "")
        page_no = (f'<div class="folio">{slides.index(i) + 1} / {len(slides)}</div>'
                   if mode == "carousel" and i in slides else "")
        sections.append(
            f'<section class="scene t-{s.template}" data-i="{i}" data-start="{starts[i] * 1000:.0f}" '
            f'data-end="{end * 1000:.0f}"><div class="stage">{_body(s, i, app, asset_dir, icon)}</div>'
            f'{sub}<div class="handle">@insumore.app</div>{page_no}</section>')

    page = (TEMPLATES / "page.html").read_text(encoding="utf-8")
    return (page.replace("{{css}}", (TEMPLATES / "style.css").read_text(encoding="utf-8"))
            .replace("{{js}}", (TEMPLATES / "timeline.js").read_text(encoding="utf-8"))
            .replace("{{mode}}", mode)
            .replace("{{brand}}", f"{r}, {g}, {b}")
            .replace("{{total}}", f"{total * 1000:.0f}")
            .replace("{{scenes}}", "\n".join(sections)))
