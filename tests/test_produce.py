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


def test_shipped_files_have_no_machine_typography(cfg, deps, apps, tmp_path):
    bad = "\u200b\u2014\u201c\u201d"
    orig = CountingClient._parse

    def parse(self, **kw):
        r = orig(self, **kw)
        r.parsed_output.caption = "가" + bad + "나"
        return r

    CountingClient._parse = parse
    deps.client = CountingClient()
    try:
        res = run(cfg, deps, apps)
    finally:
        CountingClient._parse = orig
    assert all(r.status == "done" for r in res)
    d = next((tmp_path / "runs/2026-W50").glob("0-*"))
    for n in ("reel.json", "subs.ass"):
        text = (d / n).read_text(encoding="utf-8")
        assert not any(c in text for c in bad), n
    assert not any(c in (d / "reel.json").read_text(encoding="utf-8") for c in "\u200b\u2014")


def test_voice_length_out_of_range_fails_stage(cfg, deps, apps):
    deps.tts = FakeTTS(spm=100)  # real voice much slower than the gate's estimate
    res = run(cfg, deps, apps)
    assert all(r.status == "failed" and "음성 길이" in r.reason for r in res)
    assert all("범위를 벗어납니다" in r.reason for r in res)


def test_voice_length_recorded_in_status(cfg, deps, apps, tmp_path):
    res = run(cfg, deps, apps)
    assert all(r.seconds and r.hook_seconds and r.hook_seconds < r.seconds for r in res)
    d = next((tmp_path / "runs/2026-W50").glob("0-*"))
    st = json.loads((d / "status.json").read_text(encoding="utf-8"))
    assert st["seconds"] == res[0].seconds and st["hook_seconds"] == res[0].hook_seconds
    # rerun (all done) still shows the measured length from status.json
    run(cfg, deps, apps)
    assert f"| {res[0].seconds} | done" in (d.parent / "summary.md").read_text(encoding="utf-8")


def test_summary_reason_sanitized(tmp_path):
    from agent.produce import _clean_reason
    out = _clean_reason("a|b\nc\n\n  d " + "x" * 400)
    assert "\n" not in out and "  " not in out and "\\|" in out and len(out) <= 200


def _main_env(monkeypatch, tmp_path, apps, results=None):
    import agent.produce as P
    cfg_f = tmp_path / "config.yaml"
    cfg_f.write_text(f"runs_dir: {tmp_path / 'runs'}\nslots_per_week: 2\nskills_dir: {ROOT / '.claude/skills'}\n", encoding="utf-8")
    monkeypatch.setattr(P, "load_apps", lambda d: apps)
    monkeypatch.setattr(P, "default_deps", lambda c: None)
    monkeypatch.chdir(tmp_path)
    return P, cfg_f


def test_main_unknown_only_exits_2(monkeypatch, tmp_path, apps, capsys):
    P, cfg_f = _main_env(monkeypatch, tmp_path, apps)
    assert P.main(["--week", "2026-W50", "--only", "pickit,nope", "--config", str(cfg_f)]) == 2
    assert "nope" in capsys.readouterr().err
    assert not (tmp_path / "runs/2026-W50/plan.json").exists()


def test_main_no_results_exits_1_and_writes_no_plan(monkeypatch, tmp_path, apps):
    apps = {"pickit": make_app("pickit")}
    apps["pickit"].scenarios = []  # nothing plannable
    P, cfg_f = _main_env(monkeypatch, tmp_path, apps)
    assert P.main(["--week", "2026-W50", "--config", str(cfg_f)]) == 1
    assert not (tmp_path / "runs/2026-W50/plan.json").exists()


def test_only_absent_from_saved_plan_warns(cfg, deps, apps, tmp_path, capsys):
    produce_week(cfg, "2026-W50", deps, ["pickit"], apps=apps)
    capsys.readouterr()
    produce_week(cfg, "2026-W50", deps, ["pickit", "drugalert"], apps=apps)
    err = capsys.readouterr().err
    assert "drugalert" in err and "plan.json" in err


def test_failed_script_saves_last_draft_and_hook(cfg, deps, apps, tmp_path):
    bad = json.loads(GOOD)
    bad["hashtags"] = ["#하나"]  # gate fails: hashtags must be exactly 3
    deps.client.beta.messages.parse = lambda **kw: SimpleNamespace(
        stop_reason="end_turn", stop_details=None, parsed_output=ReelDraft(**bad))
    res = run(cfg, deps, apps)
    assert all(r.status == "failed" for r in res)
    slot_dir = next((tmp_path / "runs" / "2026-W50").glob("0-*"))
    reel = json.loads((slot_dir / "reel.json").read_text(encoding="utf-8"))
    assert reel["draft"] is None and reel["last_draft"]["hashtags"] == ["#하나"]
    assert "last_draft" not in reel["gate"]
    summary = (tmp_path / "runs" / "2026-W50" / "summary.md").read_text(encoding="utf-8")
    hook = bad["hooks"][bad["chosen"]]["on_screen"]
    assert hook in summary


def test_slideshow_recorder_gets_voice_length(cfg, deps, apps):
    seen = []

    def slides(scenario, out, seconds=None):
        seen.append(seconds)
        return fake_rec(scenario, out)

    deps.recorders["web"] = slides
    res = run(cfg, deps, apps)
    assert all(r.status == "done" for r in res)
    assert seen and all(abs(s - r.seconds) < 0.05 for s, r in zip(seen, res))


def test_screens_scenario_needs_no_recorder(cfg, deps, apps, tmp_path):
    from PIL import Image
    folder = tmp_path / "shots"
    folder.mkdir()
    for i, c in enumerate(["red", "blue"]):
        Image.new("RGB", (1080, 1920), c).save(folder / f"{i}.png")
    for a in apps.values():
        a.scenarios = [Scenario(id=f"{a.id}-s", kind="screens", file=str(folder), shows="s",
                                screens=[{"file": "0.png", "shows": "a"}, {"file": "1.png", "shows": "b"}])]
    deps.recorders = {}
    cfg.formats = ["demo"]
    res = run(cfg, deps, apps)
    assert all(r.status == "done" for r in res), [r.reason for r in res]
    slot_dir = next((tmp_path / "runs" / "2026-W50").glob("0-*"))
    assert "\\an5\\pos(540,900)" in (slot_dir / "subs.ass").read_text(encoding="utf-8")


def _screens_apps(apps, tmp_path):
    from PIL import Image
    folder = tmp_path / "shots"
    folder.mkdir(exist_ok=True)
    for i, c in enumerate(["red", "blue"]):
        Image.new("RGB", (1080, 1920), c).save(folder / f"{i}.png")
    for a in apps.values():
        a.scenarios = [Scenario(id=f"{a.id}-s", kind="screens", file=str(folder), shows="s",
                                screens=[{"file": "0.png", "shows": "a"}, {"file": "1.png", "shows": "b"}])]


def _scene_draft():
    d = json.loads(GOOD)
    d["beats"][1]["scene"] = "hands holding a weekly pill organizer on a kitchen table"
    return ReelDraft(**d)


def test_scene_format_generates_photos(cfg, deps, apps, tmp_path):
    from agent.images import FakeImageGen
    _screens_apps(apps, tmp_path)
    cfg.formats = ["scene"]
    deps.images = FakeImageGen()
    deps.client.beta.messages.parse = lambda **kw: SimpleNamespace(
        stop_reason="end_turn", stop_details=None, parsed_output=_scene_draft())
    res = run(cfg, deps, apps)
    assert all(r.status == "done" for r in res), [r.reason for r in res]
    assert len(deps.images.prompts) == len(res)
    slot_dir = next((tmp_path / "runs" / "2026-W50").glob("0-*"))
    assert (slot_dir / "scenes" / "01.png").exists()
    assert (slot_dir / "raw" / "frames" / "01-scene.png").exists()
    summary = (tmp_path / "runs" / "2026-W50" / "summary.md").read_text(encoding="utf-8")
    assert "| scene |" in summary


def test_scene_without_image_api_falls_back_with_note(cfg, deps, apps, tmp_path):
    _screens_apps(apps, tmp_path)
    cfg.formats = ["scene"]
    deps.images = None
    deps.client.beta.messages.parse = lambda **kw: SimpleNamespace(
        stop_reason="end_turn", stop_details=None, parsed_output=_scene_draft())
    res = run(cfg, deps, apps)
    assert all(r.status == "done" for r in res)
    assert all("스크린샷으로 대신했습니다" in r.reason for r in res)
