import json
from pathlib import Path

import pytest

import agent.storyboard as SBM
from agent.compose import probe
from agent.config import Config
from agent.ideas import IdeaSet
from agent.models import IdeaCandidate, Scene, Storyboard
from agent.produce import Deps, produce_week
from agent.voice import FakeTTS
from tests.fakes import FakeClaude
from tests.sb_fixtures import app_with_crops

ROOT = Path(__file__).parent.parent
WEEK = "2026-W50"


def idea(title="약 봉투 3가지만 보면 돼요", total=82):
    return IdeaSet(candidates=[IdeaCandidate(
        title=title, gist="g", share_to="부모님", save_reason="r", app_link="l", needs_source=False,
        scores={"share": 30, "save": 25, "hook": 20, "fresh": 5, "app": total - 80})])


def short_sb(title="약 봉투, 3가지만 보세요"):
    return Storyboard(caption="약 봉투 세 가지만 보면 됩니다.\n\n저장해 두세요.",
                      hashtags=["#부모님약", "#복약관리", "#약봉투"],
                      scenes=[Scene(template="title", title=title, spoken="약 봉투, 세 가지만 보세요."),
                              Scene(template="point", number="1", title="식전인지 식후인지", spoken="첫째, 식전 식후."),
                              Scene(template="cta", title="샘플앱", body="프로필 링크에서 받기", spoken="링크에서 받아요.")])


@pytest.fixture(autouse=True)
def no_gate(monkeypatch):
    # The storyboard gate has its own tests; here a short storyboard keeps rendering fast.
    monkeypatch.setattr(SBM, "check_storyboard", lambda *a, **k: (0.0, []))


@pytest.fixture
def apps():
    return {"sample": app_with_crops()}


def cfg_for(tmp_path, pillars=("list",)):
    return Config(weekly_pillars=list(pillars), slots_per_week=len(pillars), runs_dir=str(tmp_path / "runs"),
                  skills_dir=str(ROOT / ".claude/skills"))


def run(tmp_path, apps, items, pillars=("list",)):
    client = FakeClaude(items)
    res = produce_week(cfg_for(tmp_path, pillars), WEEK, Deps(client=client, tts=FakeTTS()), ["sample"], apps=apps)
    return res, client, tmp_path / "runs" / WEEK


def test_slot_produces_reel_carousel_caption(tmp_path, apps):
    res, _, wk = run(tmp_path, apps, [idea(), short_sb()])
    assert [r.status for r in res] == ["done"], res[0].reason
    d = wk / "0-sample"
    for n in ["idea.json", "storyboard.json", "final.mp4", "cover.jpg", "caption.txt", "carousel/01.png"]:
        assert (d / n).exists(), n
    assert len(list((d / "carousel").glob("*.png"))) == 3
    info = probe(d / "final.mp4")
    assert (info["width"], info["height"], info["acodec"]) == (1080, 1920, "aac")
    assert (d / "caption.txt").read_text(encoding="utf-8").endswith("#부모님약 #복약관리 #약봉투\n")
    r = res[0]
    assert (r.pillar, r.idea_title, r.idea_score, r.slides) == ("list", "약 봉투 3가지만 보면 돼요", 82, 3)


def test_relate_slot_has_no_carousel(tmp_path, apps):
    res, _, wk = run(tmp_path, apps, [idea(), short_sb()], pillars=("relate",))
    assert res[0].status == "done", res[0].reason
    assert not (wk / "0-sample" / "carousel").exists() and res[0].slides == 0


def test_overflow_triggers_one_rewrite(tmp_path, apps):
    res, client, _ = run(tmp_path, apps, [idea(), short_sb(title="가" * 40), short_sb()])
    assert res[0].status == "done", res[0].reason
    assert len(client.calls) == 3
    assert "title" in client.calls[2]["messages"][0]["content"]


def test_overflow_twice_fails_slot(tmp_path, apps):
    res, client, _ = run(tmp_path, apps, [idea(), short_sb(title="가" * 40), short_sb(title="나" * 40)])
    assert res[0].status == "failed" and "넘" in res[0].reason


def test_idea_none_fails_slot_with_reason(tmp_path, apps):
    res, _, wk = run(tmp_path, apps, [idea(total=40), idea(total=40)])
    assert res[0].status == "failed" and res[0].reason.startswith("아이디어 실패")


def test_summary_columns(tmp_path, apps, monkeypatch):
    import agent.ideas as I
    monkeypatch.setattr(I, "find_sources", lambda *a, **k: [])
    res, _, wk = run(tmp_path, apps, [idea(), short_sb()], pillars=("news",))
    text = (wk / "summary.md").read_text(encoding="utf-8")
    assert "| 슬롯 | 기둥 | 앱 | 아이디어 제목 | 심사 점수 | 출처 수 | 릴스 길이 | 카드 장수 | 상태 | 사유·참고 |" in text
    assert "뉴스 출처 없음 → list로 대체" in text
    assert "| list |" in text and "| 82 |" in text


def test_rerun_skips_done_slots(tmp_path, apps):
    run(tmp_path, apps, [idea(), short_sb()])
    res, client, _ = run(tmp_path, apps, [])
    assert res[0].status == "done" and client.calls == []


def test_one_failing_slot_does_not_stop_others(tmp_path):
    apps = {"sample": app_with_crops()}
    res, _, _ = run(tmp_path, apps, [idea(total=10), idea(total=10), idea(), short_sb()], pillars=("list", "dont"))
    assert [r.status for r in res] == ["failed", "done"]


def test_summary_reason_sanitized():
    from agent.produce import _clean_reason
    out = _clean_reason("a|b\nc\n\n  d " + "x" * 400)
    assert "\n" not in out and "  " not in out and "\\|" in out and len(out) <= 200


def _main_env(monkeypatch, tmp_path, apps):
    import agent.produce as P
    cfg_f = tmp_path / "config.yaml"
    cfg_f.write_text(f"runs_dir: {tmp_path / 'runs'}\nslots_per_week: 1\nweekly_pillars: [list]\n"
                     f"skills_dir: {ROOT / '.claude/skills'}\n", encoding="utf-8")
    monkeypatch.setattr(P, "load_apps", lambda d: apps)
    monkeypatch.setattr(P, "default_deps", lambda c: None)
    monkeypatch.chdir(tmp_path)
    return P, cfg_f


def test_main_unknown_only_exits_2(monkeypatch, tmp_path, apps, capsys):
    P, cfg_f = _main_env(monkeypatch, tmp_path, apps)
    assert P.main(["--week", WEEK, "--only", "sample,nope", "--config", str(cfg_f)]) == 2
    assert "nope" in capsys.readouterr().err


def test_main_no_results_exits_1_and_writes_no_plan(monkeypatch, tmp_path, apps):
    apps["sample"].pillars = ["relate"]  # nothing plannable for a list week
    P, cfg_f = _main_env(monkeypatch, tmp_path, apps)
    assert P.main(["--week", WEEK, "--config", str(cfg_f)]) == 1
    assert not (tmp_path / "runs" / WEEK / "plan.json").exists()
