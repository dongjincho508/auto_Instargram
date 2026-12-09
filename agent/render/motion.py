"""Capture the storyboard page with Playwright: a reel (frames piped to ffmpeg) or carousel PNGs."""
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Literal

from playwright.sync_api import Page, sync_playwright

from agent.models import AppProfile, Storyboard
from agent.render.page import build_page

# A browser that `playwright install` did not put in Playwright's own cache (e.g. a preinstalled one).
CHROMIUM = os.environ.get("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None)
SIZES = {"reel": (1080, 1920), "carousel": (1080, 1350)}


class Overflow(Exception):
    """Text that does not fit its box. items: [{"scene": i, "field": name}]"""

    def __init__(self, items: list[dict]):
        super().__init__(f"text overflows: {items}")
        self.items = items


@contextmanager
def _page(sb: Storyboard, app: AppProfile, starts: list[float], total: float,
          mode: Literal["reel", "carousel"]) -> Iterator[Page]:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "page.html").write_text(build_page(sb, app, starts, total, mode, work), encoding="utf-8")
        w, h = SIZES[mode]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROMIUM) if CHROMIUM else pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                page.goto((work / "page.html").as_uri())
                page.evaluate("document.fonts.ready.then(() => true)")
                page.wait_for_load_state("load")
                page.evaluate("window.buildTimeline()")
                yield page
            finally:
                browser.close()


def _check(page: Page) -> None:
    items = page.evaluate("window.overflow()")
    if items:
        raise Overflow(items)


def grab_frames(sb: Storyboard, app: AppProfile, starts: list[float], total: float, workdir: Path,
                times: list[float]) -> list[bytes]:
    """PNG bytes of the reel at the given seconds (for checks and previews)."""
    with _page(sb, app, starts, total, "reel") as page:
        out = []
        for t in times:
            page.evaluate("ms => window.seek(ms)", t * 1000)
            out.append(page.screenshot(type="png"))
        return out


def render_reel(sb: Storyboard, app: AppProfile, starts: list[float], total: float, out: Path,
                fps: int = 30) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with _page(sb, app, starts, total, "reel") as page:
        _check(page)
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-r", str(fps), str(out)],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        last_sig, last = None, b""
        try:
            for k in range(round(total * fps)):
                sig = page.evaluate("ms => window.seek(ms)", k / fps * 1000)
                if sig != last_sig:
                    last, last_sig = page.screenshot(type="jpeg", quality=92), sig
                ff.stdin.write(last)
        finally:
            ff.stdin.close()
            err = ff.stderr.read().decode(errors="replace")
            if ff.wait() != 0:
                raise RuntimeError(f"ffmpeg failed: {err[-2000:]}")
    return out


def render_carousel(sb: Storyboard, app: AppProfile, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(sb.scenes)
    paths: list[Path] = []
    with _page(sb, app, list(range(n)), float(n), "carousel") as page:
        _check(page)
        for i, s in enumerate(sb.scenes):
            if not s.in_carousel:
                continue
            page.evaluate("i => window.showOnly(i)", i)
            p = out_dir / f"{len(paths) + 1:02d}.png"
            page.screenshot(path=str(p), type="png")
            paths.append(p)
    return paths
