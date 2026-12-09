from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from agent.config import Config
from agent.models import AppProfile, IdeaCandidate, PlanSlot, Scene, Screen, Storyboard


@pytest.fixture
def app_dict():
    return yaml.safe_load(Path("tests/fixtures/apps/sample.yaml").read_text(encoding="utf-8"))


def test_old_plan_slot_defaults_pillar():
    s = PlanSlot(week="2026-W50", index=0, day="mon", app_id="a", problem="p",
                 scenario_id="s", hook_formula_hint="h", format="demo")
    assert s.pillar == "list"


def test_app_defaults_to_all_pillars(app_dict):
    assert AppProfile(**app_dict).pillars == ["news", "list", "dont", "relate"]


def test_app_rejects_unknown_pillar(app_dict):
    with pytest.raises(ValidationError):
        AppProfile(**{**app_dict, "pillars": ["memes"]})


def test_candidate_total():
    c = IdeaCandidate(title="t", gist="g", share_to="부모님", save_reason="r", app_link="l",
                      needs_source=False, scores={"share": 30, "save": 20, "hook": 25, "fresh": 5, "app": 10})
    assert c.total == 90


def test_screen_crops_default_empty():
    assert Screen(file="a.png", shows="x").crops == []


def test_storyboard_scene_rejects_unknown_template():
    with pytest.raises(ValidationError):
        Storyboard(scenes=[Scene(template="video")], caption="c", hashtags=[])


def test_config_slots_match_pillars():
    with pytest.raises(ValidationError):
        Config(slots_per_week=4, weekly_pillars=["news", "list", "list", "dont", "relate"])


def test_config_default_weekly_mix():
    assert Config().weekly_pillars == ["news", "list", "list", "dont", "relate"]
