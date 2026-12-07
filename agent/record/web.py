import os
import tempfile
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

from agent.record.mockup import mockup_video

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


SECONDS_PER_SHOT = 2.5


def record_web(
    scenario_file: Path, out: Path, executable_path: str | None = None, seconds: float | None = None
) -> Path:
    """Screenshot the page after every step and turn the shots into a slideshow.

    Shots are taken at 360x640 with device scale 3, so each is a sharp 1080x1920 frame.
    (Playwright's own video draws the small viewport in a corner of a larger frame.)
    `seconds` spreads the shots evenly over the voice length; default 2.5 s per shot.
    """
    scen = yaml.safe_load(Path(scenario_file).read_text(encoding="utf-8"))
    executable_path = executable_path or os.environ.get("PW_CHROMIUM_PATH") or None
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        shots: list[bytes] = []

        def shoot(page) -> None:
            png = page.screenshot(type="png")
            if not shots or shots[-1] != png:  # skip steps that changed nothing
                shots.append(png)

        with sync_playwright() as p:
            browser = _launch(p, executable_path)
            ctx = browser.new_context(
                viewport={"width": 360, "height": 640},
                device_scale_factor=3,
                # Some sites (PickIt /play) open their app screen only for their own app's webview UA.
                **({"user_agent": scen["user_agent"]} if scen.get("user_agent") else {}),
            )
            page = ctx.new_page()
            page.goto(scen["url"])
            page.wait_for_timeout(STEP_PAUSE_MS)
            shoot(page)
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
                shoot(page)
            ctx.close()
            browser.close()
        shot_dir = Path(tmp) / "shots"
        shot_dir.mkdir()
        for i, png in enumerate(shots):
            (shot_dir / f"{i:02d}.png").write_bytes(png)
        return mockup_video(shot_dir, seconds or SECONDS_PER_SHOT * len(shots), out)
