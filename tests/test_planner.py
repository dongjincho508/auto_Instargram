import json
from pathlib import Path

import pytest

from agent.config import Config
from agent.models import AppProfile, PlanSlot, Scenario
from agent.planner import plan_week

ROOT = Path(__file__).parent.parent


def _app(id, weight=1.0, cap=None):
    return AppProfile(
        id=id, name=id, package=f"pkg.{id}", audience="a",
        problems=[f"{id}-p1", f"{id}-p2"], features=["f"], banned_phrases=[],
        tone="t", music_mood="calm", link="l", weight=weight, max_per_two_weeks=cap,
        scenarios=[
            Scenario(id=f"{id}-web", kind="web", file="x.yaml", shows="s"),
            Scenario(id=f"{id}-mock", kind="mockup", file="y.yaml", shows="s"),
        ],
    )


@pytest.fixture
def apps():
    return {
        "pickit": _app("pickit"),
        "drugalert": _app("drugalert"),
        "dresscode": _app("dresscode"),
        "pointclock": _app("pointclock", cap=1),
    }


@pytest.fixture
def cfg():
    return Config(skills_dir=str(ROOT / ".claude/skills"))


def test_five_slots_no_back_to_back(apps, cfg):
    s = plan_week(apps, cfg, "2026-W50", [])
    assert len(s) == 5 and all(a.app_id != b.app_id for a, b in zip(s, s[1:]))
    assert [x.day for x in s] == cfg.days and [x.index for x in s] == list(range(5))


def test_pointclock_cap_across_weeks(apps, cfg):
    w1 = plan_week(apps, cfg, "2026-W50", [])
    w2 = plan_week(apps, cfg, "2026-W51", w1)
    assert sum(x.app_id == "pointclock" for x in w1 + w2) <= 1


def test_cap_year_rollover(apps, cfg):
    prev = [PlanSlot(week="2026-W53", index=0, day="mon", app_id="pointclock",
                     problem="pointclock-p1", scenario_id="pointclock-web", hook_formula_hint="1")]
    s = plan_week(apps, cfg, "2027-W01", prev)
    assert all(x.app_id != "pointclock" for x in s)


def test_only_apps(apps, cfg):
    assert {x.app_id for x in plan_week(apps, cfg, "2026-W50", [], ["pickit", "drugalert"])} == {"pickit", "drugalert"}


def test_deterministic(apps, cfg):
    assert plan_week(apps, cfg, "2026-W50", []) == plan_week(apps, cfg, "2026-W50", [])


def test_skips_apps_without_scenarios(apps, cfg):
    apps["dresscode"] = apps["dresscode"].model_copy(update={"scenarios": []})
    assert "dresscode" not in {x.app_id for x in plan_week(apps, cfg, "2026-W50", [])}


def test_all_capped_skips_slots(cfg):
    a = {"pointclock": _app("pointclock", cap=1)}
    s = plan_week(a, cfg, "2026-W50", [])
    assert len(s) == 1


def test_weight_tiebreak(cfg):
    a = {"a": _app("a", weight=1), "b": _app("b", weight=3)}
    assert plan_week(a, cfg, "2026-W50", [])[0].app_id == "b"


def test_problem_scenario_rotate(apps, cfg):
    s = plan_week(apps, cfg, "2026-W50", [], ["pickit", "drugalert"])
    pk = [x for x in s if x.app_id == "pickit"]
    assert len(pk) >= 2 and pk[0].problem != pk[1].problem and pk[0].scenario_id != pk[1].scenario_id


def test_hook_hints_valid_and_skip_recent4(apps, cfg):
    ids = {str(h["id"]) for h in json.loads((ROOT / ".claude/skills/ig-reel/hooks.json").read_text(encoding="utf-8"))["hooks"]}
    s = plan_week(apps, cfg, "2026-W50", [])
    hints = [x.hook_formula_hint for x in s]
    assert set(hints) <= ids
    for i in range(len(hints)):
        assert hints[i] not in hints[max(0, i - 4):i]


def test_pillars_follow_weekly_mix(apps, cfg):
    plan = plan_week(apps, cfg, "2026-W50", [])
    assert [s.pillar for s in plan] == ["news", "list", "list", "dont", "relate"]


def test_app_without_pillar_is_skipped_for_it(apps, cfg):
    for a in apps.values():
        a.pillars = ["list"]
    apps["drugalert"].pillars = ["list", "relate"]
    plan = plan_week(apps, cfg, "2026-W50", [])
    assert [s.app_id for s in plan if s.pillar == "relate"] == ["drugalert"]
    assert not any(s.pillar in ("news", "dont") for s in plan)


def test_old_plan_rows_load_as_list_pillar(apps, cfg):
    old = {"week": "2026-W49", "index": 0, "day": "mon", "app_id": "pickit", "problem": "p",
           "scenario_id": "pickit-web", "hook_formula_hint": "h", "format": "quiz"}
    history = [PlanSlot(**json.loads(json.dumps(old)))]
    assert history[0].pillar == "list"
    plan = plan_week(apps, cfg, "2026-W50", history)
    assert plan[0].app_id != "pickit"
