import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.compose import probe
from agent.config import Config
from agent.models import AppProfile, ReelDraft, Scenario
from agent.produce import Deps, produce_week
from agent.voice import FakeTTS

ROOT = Path(__file__).parent.parent
GOOD = (ROOT / "tests/fixtures/drafts/good.json").read_text(encoding="utf-8")


class CountingClient:
    def __init__(self):
        self.count = 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.count += 1
        return SimpleNamespace(stop_reason="end_turn", stop_details=None,
                               parsed_output=ReelDraft(**json.loads(GOOD)))


def fake_rec(scenario, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x240:rate=10:duration=1", "-pix_fmt", "yuv420p", str(out)],
                   check=True)
    return out


def boom(scenario, out):
    raise RuntimeError("브라우저 죽음")


def make_app(i, kind="web"):
    return AppProfile(
        id=i, name=i, package=f"com.{i}", audience="a", problems=["p1", "p2"], features=["f"],
        banned_phrases=["치료"], tone="t", music_mood="calm", link="https://x.y",
        scenarios=[Scenario(id=f"{i}-s", kind=kind, file="x", shows="s")],
    )


@pytest.fixture
def apps():
    return {"pickit": make_app("pickit"), "drugalert": make_app("drugalert")}


@pytest.fixture
def cfg(tmp_path):
    return Config(slots_per_week=2, runs_dir=str(tmp_path / "runs"), skills_dir=str(ROOT / ".claude/skills"))


@pytest.fixture
def deps():
    return Deps(client=CountingClient(), tts=FakeTTS(),
                recorders={"web": fake_rec, "android": fake_rec, "mockup": fake_rec},
                apk_token="")


def run(cfg, deps, apps, **kw):
    return produce_week(cfg, "2026-W50", deps, ["pickit", "drugalert"], apps=apps, **kw)


def test_all_done_outputs(cfg, deps, apps, tmp_path):
    res = run(cfg, deps, apps)
    assert len(res) == 2 and all(r.status == "done" for r in res)
    wk = tmp_path / "runs/2026-W50"
    assert (wk / "plan.json").exists()
    d = next(wk.glob("0-*"))
    for n in ["slot.json", "reel.json", "voice.wav", "subs.ass", "final.mp4", "cover.jpg", "status.json"]:
        assert (d / n).exists(), n
    info = probe(d / "final.mp4")
    assert info["width"] == 1080 and info["height"] == 1920


def test_one_failing_slot_does_not_stop_others(cfg, deps, apps):
    calls = {"n": 0}

    def flaky(s, o):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("x")
        return fake_rec(s, o)

    deps.recorders["web"] = flaky
    res = run(cfg, deps, apps)
    assert {r.status for r in res} == {"done", "failed"}
    assert any("녹화" in r.reason for r in res if r.status == "failed")


def test_all_failed_status(cfg, deps, apps):
    deps.recorders["web"] = boom
    res = run(cfg, deps, apps)
    assert all(r.status == "failed" for r in res)


def test_rerun_skips_done_slots(cfg, deps, apps):
    run(cfg, deps, apps)
    before = deps.client.count
    res = run(cfg, deps, apps)
    assert deps.client.count == before
    assert all(r.status == "done" for r in res)


def test_rerun_retries_failed(cfg, deps, apps):
    deps.recorders["web"] = boom
    run(cfg, deps, apps)
    deps.recorders["web"] = fake_rec
    res = run(cfg, deps, apps)
    assert all(r.status == "done" for r in res)


def test_tts_failure_named(cfg, deps, apps):
    class BadTTS:
        def synth(self, text, out):
            raise RuntimeError("quota")

    deps.tts = BadTTS()
    res = run(cfg, deps, apps)
    assert all("음성 합성 실패" in r.reason for r in res)


def test_summary_written(cfg, deps, apps, tmp_path):
    run(cfg, deps, apps)
    text = (tmp_path / "runs/2026-W50/summary.md").read_text(encoding="utf-8")
    assert "훅 점수" in text


def test_summary_seconds_measured_not_gate_estimate(cfg, deps, apps, tmp_path):
    res = run(cfg, deps, apps)
    d = tmp_path / "runs/2026-W50"
    import re
    assert re.search(r"\| \d+\.\d \| done", (d / "summary.md").read_text(encoding="utf-8"))
    from agent.produce import _load_info
    info = {"seconds": 1.23}
    for k, v in _load_info(next(d.glob("0-*")) / "reel.json").items():
        info.setdefault(k, v)
    assert info["seconds"] == 1.23


def test_unknown_app_in_reused_plan_fails_slot_only(cfg, deps, apps, tmp_path):
    run(cfg, deps, apps)
    d = tmp_path / "runs/2026-W50"
    (d / "1-drugalert" / "status.json").unlink(missing_ok=True)
    for f in d.glob("*-*/status.json"):
        f.unlink()
    res = produce_week(cfg, "2026-W50", deps, apps={"pickit": apps["pickit"]})
    assert {r.status for r in res} == {"done", "failed"}
    assert any("앱 정보 없음" in r.reason for r in res)


def test_history_reads_earlier_weeks_only(tmp_path):
    from agent.produce import _history
    from agent.models import PlanSlot
    s = PlanSlot(week="2026-W49", index=0, day="mon", app_id="pickit", problem="p",
                 scenario_id="x", hook_formula_hint="h")
    for w in ("2026-W49", "2026-W50"):
        (tmp_path / w).mkdir()
        (tmp_path / w / "plan.json").write_text(json.dumps([s.model_dump()]))
    assert len(_history(tmp_path, "2026-W50")) == 1
