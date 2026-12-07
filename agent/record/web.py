import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

STEP_PAUSE_MS = 600


def _launch(p, executable_path: str | None):
    if executable_path:
        return p.chromium.launch(executable_path=executable_path)
    try:
        return p.chromium.launch()
    except Exception:
        # pip playwright may expect a newer browser build than the pre-installed one
        for cand in sorted(Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome")):
            return p.chromium.launch(executable_path=str(cand))
        raise


def record_web(scenario_file: Path, out: Path, executable_path: str | None = None) -> Path:
    scen = yaml.safe_load(Path(scenario_file).read_text(encoding="utf-8"))
    executable_path = executable_path or os.environ.get("PW_CHROMIUM_PATH") or None
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        with sync_playwright() as p:
            browser = _launch(p, executable_path)
            ctx = browser.new_context(
                viewport={"width": 360, "height": 640},
                device_scale_factor=3,
                record_video_dir=tmp,
                record_video_size={"width": 1080, "height": 1920},
                # Some sites (PickIt /play) open their app screen only for their own app's webview UA.
                **({"user_agent": scen["user_agent"]} if scen.get("user_agent") else {}),
            )
            page = ctx.new_page()
            page.goto(scen["url"])
            page.wait_for_timeout(STEP_PAUSE_MS)
            for step in scen.get("steps", []):
                if "goto" in step:
                    page.goto(step["goto"])
                elif "click" in step:
                    page.click(step["click"])
                elif "fill" in step:
                    selector, text = step["fill"]
                    page.fill(selector, text)
                elif "wait" in step:
                    page.wait_for_timeout(int(float(step["wait"]) * 1000))
                elif "scroll" in step:
                    page.mouse.wheel(0, int(step["scroll"]))
                else:
                    raise ValueError(f"unknown step: {step}")
                page.wait_for_timeout(STEP_PAUSE_MS)
            video = page.video
            ctx.close()  # flushes the webm
            webm = Path(tmp) / "raw.webm"
            video.save_as(str(webm))
            browser.close()
        proc = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(webm),
             "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2",
             "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out)],
            capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg conversion failed: {proc.stderr}")
    return out
