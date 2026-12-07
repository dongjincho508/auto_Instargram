from pathlib import Path

import yaml

from agent.record.web import record_web
from tests.conftest import probe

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
    assert info["codec"] == "h264" and round(info["fps"]) == 30
