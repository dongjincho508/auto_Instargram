"""Reels from an app's store screenshots.

Layout per beat (cut exactly on each beat start):
  - hook (first beat): the screenshot blurred and darkened, big hook text in the middle;
    the problem comes first, no UI yet.
  - feature beats: the screenshot the script chose, as a rounded card with a shadow over a
    blurred copy of itself; the caption sits under the card.
  - last beat (CTA): app icon and name over the blurred background; the caption below.
  - a feature beat may instead show an AI situation photo (scene) or a designed card
    (agent/record/cards.py); a hook with a scene photo uses it as its background.
Every frame zooms in slowly so the still images never look frozen.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from agent.models import Beat, Scenario
from agent.record.cards import brand_color, card_frame, scene_frame
from agent.record.mockup import slideshow

W, H = 1080, 1920
FONT = Path("assets/fonts/Pretendard-Bold.otf")

CARD_TOP, CARD_BOTTOM, CARD_MAX_W = 140, 1400, 800
CARD_RADIUS = 44
ICON_SIZE, ICON_CY = 300, 640

# Caption placement for build_ass: (alignment, x, y, font size)
HOOK_CAPTION = (5, 540, 900, 112)
FEATURE_CAPTION = (2, 540, 1580, 80)  # bottom edge just above the Instagram caption area
CTA_CAPTION = (5, 540, 1150, 86)


def roles(beats: list[Beat]) -> list[str]:
    """hook / feature / cta for each beat (a 2-beat reel has no CTA card)."""
    out = []
    for i in range(len(beats)):
        if i == 0:
            out.append("hook")
        elif i == len(beats) - 1 and len(beats) >= 3:
            out.append("cta")
        else:
            out.append("feature")
    return out


def caption_layout(beats: list[Beat]) -> list[tuple[int, int, int, int]]:
    table = {"hook": HOOK_CAPTION, "feature": FEATURE_CAPTION, "cta": CTA_CAPTION}
    return [table[r] for r in roles(beats)]


def assign_screens(beats: list[Beat], n_screens: int) -> list[int]:
    """Screen index for every beat: the script's choice when valid, otherwise the next unused one."""
    picks: list[int] = []
    nxt = 0
    for b in beats:
        if b.screen is not None and 0 <= b.screen < n_screens:
            picks.append(b.screen)
            nxt = (b.screen + 1) % n_screens
        else:
            picks.append(nxt)
            nxt = (nxt + 1) % n_screens
    # hook and CTA backgrounds borrow the first and last feature screens
    rs = roles(beats)
    features = [p for p, r in zip(picks, rs) if r == "feature"]
    if features:
        picks = [features[0] if r == "hook" else features[-1] if r == "cta" else p
                 for p, r in zip(picks, rs)]
    return picks


def _cover(img: Image.Image) -> Image.Image:
    scale = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((left, top, left + W, top + H))


def _background(shot: Image.Image, darken: float) -> Image.Image:
    bg = _cover(shot).filter(ImageFilter.GaussianBlur(48))
    return Image.blend(bg, Image.new("RGB", (W, H), "black"), darken)


def _rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def _paste_with_shadow(canvas: Image.Image, card: Image.Image, x: int, y: int) -> None:
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    box = Image.new("RGBA", card.size, (0, 0, 0, 150))
    box.putalpha(Image.eval(card.getchannel("A"), lambda a: a * 150 // 255))
    shadow.paste(box, (x, y + 24), box)
    shadow = shadow.filter(ImageFilter.GaussianBlur(30))
    canvas.alpha_composite(shadow)
    canvas.alpha_composite(card, (x, y))


def feature_frame(shot: Image.Image) -> Image.Image:
    canvas = _background(shot, 0.35).convert("RGBA")
    max_h = CARD_BOTTOM - CARD_TOP
    scale = min(max_h / shot.height, CARD_MAX_W / shot.width)
    card = _rounded(shot.convert("RGB").resize(
        (round(shot.width * scale), round(shot.height * scale)), Image.LANCZOS), CARD_RADIUS)
    x = (W - card.width) // 2
    y = CARD_TOP + (max_h - card.height) // 2
    _paste_with_shadow(canvas, card, x, y)
    return canvas.convert("RGB")


def hook_frame(shot: Image.Image) -> Image.Image:
    return _background(shot, 0.6)


def cta_frame(shot: Image.Image, icon: Image.Image | None, name: str) -> Image.Image:
    canvas = _background(shot, 0.6).convert("RGBA")
    if icon is not None:
        ic = _rounded(icon.convert("RGB").resize((ICON_SIZE, ICON_SIZE), Image.LANCZOS), 66)
        _paste_with_shadow(canvas, ic, (W - ICON_SIZE) // 2, ICON_CY - ICON_SIZE // 2)
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(FONT), 92) if FONT.exists() else ImageFont.load_default()
    draw.text((W // 2, ICON_CY + ICON_SIZE // 2 + 90), name, font=font, fill="white", anchor="mm",
              stroke_width=4, stroke_fill="black")
    return canvas.convert("RGB")


def render_frames(scenario: Scenario, app_name: str, beats: list[Beat], out_dir: Path,
                  scenes: dict[int, Path] | None = None) -> list[Path]:
    """One frame per beat. `scenes` maps beat index -> generated photo for that beat's scene.

    Feature beats show, in order of preference: their scene photo, their card, their screenshot.
    A hook with a scene photo uses it as the background instead of a blurred screenshot.
    """
    scenes = scenes or {}
    folder = Path(scenario.file)
    shots = [Image.open(folder / s.file).convert("RGB") for s in scenario.screens]
    icon_path = folder / "icon.png"
    icon = Image.open(icon_path) if icon_path.exists() else None
    brand = brand_color(icon)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for i, (beat, role, pick) in enumerate(zip(beats, roles(beats), assign_screens(beats, len(shots)))):
        shot = shots[pick]
        photo = Image.open(scenes[i]) if i in scenes else None
        if role == "hook":
            img = scene_frame(photo, darken=0.45) if photo else hook_frame(shot)
            kind = "hook"
        elif role == "cta":
            img, kind = cta_frame(shot, icon, app_name), "cta"
        elif photo is not None:
            img, kind = scene_frame(photo), "scene"
        elif beat.card is not None:
            img, kind = card_frame(beat.card, brand), "card"
        else:
            img, kind = feature_frame(shot), "feature"
        path = out_dir / f"{i:02d}-{kind}.png"
        img.save(path)
        frames.append(path)
    return frames


def screens_video(scenario: Scenario, app_name: str, beats: list[Beat], starts: list[float],
                  total: float, out: Path, scenes: dict[int, Path] | None = None) -> Path:
    """Cut on every beat start; the last frame runs to `total`."""
    frames = render_frames(scenario, app_name, beats, Path(out).parent / "frames", scenes)
    ends = list(starts[1:]) + [total]
    durations = [max(0.1, e - s) for s, e in zip(starts, ends)]
    return slideshow(frames, durations, out)
