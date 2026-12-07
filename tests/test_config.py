from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.config import load_apps, load_config


def test_load_config_defaults(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("slots_per_week: 5\n")
    c = load_config(p)
    assert c.hook_pass == 50 and c.max_attempts == 3 and c.tts_voice == "ko-KR-Neural2-A"


def test_load_apps_reads_profiles():
    apps = load_apps(Path("tests/fixtures/apps"))
    a = apps["sample"]
    assert a.scenarios[0].kind == "web" and a.banned_phrases == ["치료"]


BASE = """id: x
name: X
package: p
audience: a
problems: []
features: []
banned_phrases: []
tone: t
music_mood: calm
link: l
"""


def test_load_apps_rejects_unknown_scenario_kind(tmp_path):
    (tmp_path / "x.yaml").write_text(
        BASE + "scenarios: [{id: s, kind: ios, file: f, shows: y}]\n"
    )
    with pytest.raises(ValidationError):
        load_apps(tmp_path)


def test_android_requires_apk(tmp_path):
    (tmp_path / "x.yaml").write_text(
        BASE + "scenarios: [{id: s, kind: android, file: f, shows: y}]\n"
    )
    with pytest.raises(ValidationError):
        load_apps(tmp_path)


def test_android_with_apk_ok(tmp_path):
    (tmp_path / "x.yaml").write_text(
        BASE
        + "scenarios: [{id: s, kind: android, file: f, shows: y, apk: {repo: o/r, tag: v1, asset: a.apk}}]\n"
    )
    assert load_apps(tmp_path)["x"].scenarios[0].apk.tag == "v1"


def test_id_must_match_filename(tmp_path):
    (tmp_path / "y.yaml").write_text(BASE + "scenarios: []\n")
    with pytest.raises(ValueError):
        load_apps(tmp_path)
