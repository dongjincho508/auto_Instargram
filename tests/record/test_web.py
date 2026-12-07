from pathlib import Path

import yaml

from agent.record.web import record_web
from agent.compose import probe

SITE = Path(__file__).parent.parent / "fixtures" / "site" / "index.html"


def test_record_web_local_fixture(tmp_path):
    scen = tmp_path / "s.yaml"
    scen.write_text(yaml.safe_dump({
        "url": SITE.resolve().as_uri(),
        "steps": [{"fill": ["#name", "hi"]}, {"click": "#go"}, {"scroll": 300}, {"wait": 0.5}],
    }))
    out = record_web(scen, tmp_path / "r.mp4")
    info = probe(out)
    assert info["width"] == 1080 and info["height"] == 1920
    assert info["duration"] > 1
    assert info["vcodec"] == "h264" and round(info["fps"]) == 30


def test_scenario_user_agent_is_sent(tmp_path):
    page = tmp_path / "ua.html"
    page.write_text(
        "<html><body><script>"
        "if (navigator.userAgent.includes('PickitApp')) {"
        "document.body.innerHTML = '<button id=go>go</button>'; }"
        "</script></body></html>", encoding="utf-8")
    scen = tmp_path / "s.yaml"
    scen.write_text(yaml.safe_dump({
        "url": page.resolve().as_uri(),
        "user_agent": "Mozilla/5.0 (Linux; Android 14; Pixel 6; wv) PickitApp/1.0",
        "steps": [{"click": "#go"}],
    }))
    assert record_web(scen, tmp_path / "r.mp4").exists()
