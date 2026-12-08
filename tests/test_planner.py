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


def test_formats_rotate_per_app_and_need_screens():
    from agent.models import AppProfile, Scenario
    def app(i, kind):
        return AppProfile(id=i, name=i, package=i, audience="a", problems=["p"], features=["f"],
                          banned_phrases=[], tone="t", music_mood="calm", link="https://x.y",
                          scenarios=[Scenario(id=f"{i}-s", kind=kind, file="x", shows="s",
                                              **({"screens": [{"file": "a.png", "shows": "a"}]}
                                                 if kind == "screens" else {}))])
    apps = {"a": app("a", "screens"), "b": app("b", "screens"), "w": app("w", "web")}
    cfg = Config(slots_per_week=5)
    history: list = []
    seen: dict[str, list[str]] = {"a": [], "b": [], "w": []}
    for wk in ["2026-W50", "2026-W51", "2026-W52"]:
        plan = plan_week(apps, cfg, wk, history)
        history += plan
        for s in plan:
            seen[s.app_id].append(s.format)
    assert set(seen["w"]) == {"demo"}
    for i in ("a", "b"):
        f = seen[i]
        assert len(set(f[:5])) == len(f[:5]), f   # no repeat before all five are used
