import json
from pathlib import Path

import pytest
import yaml

import agent.ideas as ideas
from agent.config import Config
from agent.ideas import IdeaSet, machine_reasons, pick_idea, recent_titles
from agent.models import AppProfile, IdeaCandidate, PlanSlot, Source
from tests.fakes import FakeClaude

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app():
    return AppProfile(**yaml.safe_load(Path("tests/fixtures/apps/sample.yaml").read_text(encoding="utf-8")))


@pytest.fixture
def cfg():
    return Config(skills_dir=str(ROOT / ".claude/skills"))


def slot(pillar):
    return PlanSlot(week="2026-W51", index=0, day="mon", app_id="sample", problem="p",
                    scenario_id="s1", hook_formula_hint="h", pillar=pillar)


def cand(title, total, urls=(), needs=False):
    share = min(30, total)
    rest = total - share
    return IdeaCandidate(title=title, gist="g", share_to="동료", save_reason="r", app_link="l",
                         needs_source=needs, source_urls=list(urls),
                         scores={"share": share, "save": rest, "hook": 0, "fresh": 0, "app": 0})


SRC = Source(url="https://a.go.kr/1", title="A", quote="1월부터 시행")


def test_rejects_title_starting_with_app_name(app):
    assert machine_reasons(cand("샘플앱으로 기록하는 법", 90), app, "list", [])


def test_rejects_banned_phrase(app):
    assert machine_reasons(cand("기록으로 치료하는 습관", 90), app, "list", [])


def test_news_without_matching_source_rejected(app):
    r = machine_reasons(cand("1월부터 바뀌는 것 3가지", 90, urls=["https://other"]), app, "news", [SRC])
    assert any("출처" in x for x in r)
    assert machine_reasons(cand("1월부터 바뀌는 것 3가지", 90, urls=[SRC.url]), app, "news", [SRC]) == []


def test_needs_source_applies_outside_news(app):
    assert machine_reasons(cand("하루 물 2리터의 진실", 90, needs=True), app, "list", [])


def test_news_with_no_sources_downgrades_to_list(app, cfg, monkeypatch):
    monkeypatch.setattr(ideas, "find_sources", lambda *a, **k: [])
    client = FakeClaude([IdeaSet(candidates=[cand("기록 미루는 사람 특징 4가지", 80)])])
    brief = pick_idea(client, cfg, app, slot("news"), [])
    assert brief.pillar == "list" and brief.downgraded
    assert "list" in client.calls[0]["messages"][0]["content"]


def test_news_keeps_only_matching_sources(app, cfg, monkeypatch):
    other = Source(url="https://b.example/2", title="B", quote="q")
    monkeypatch.setattr(ideas, "find_sources", lambda *a, **k: [SRC, other])
    client = FakeClaude([IdeaSet(candidates=[cand("1월부터 바뀌는 기록 규칙", 80, urls=[SRC.url])])])
    brief = pick_idea(client, cfg, app, slot("news"), [])
    assert brief.pillar == "news" and brief.sources == [SRC]
    assert SRC.quote in client.calls[0]["messages"][0]["content"]


def test_picks_highest_passing_candidate(app, cfg):
    client = FakeClaude([IdeaSet(candidates=[cand("기록 잊는 이유 3가지", 60), cand("샘플앱 쓰는 법", 85),
                                             cand("매일 기록 못하는 사람 특징", 75)])])
    brief = pick_idea(client, cfg, app, slot("list"), [])
    assert brief.idea.title == "매일 기록 못하는 사람 특징"
    assert len(brief.rejected) == 2


def test_retries_once_then_none(app, cfg):
    low = IdeaSet(candidates=[cand("기록 잊는 이유", 50)])
    client = FakeClaude([low, low])
    assert pick_idea(client, cfg, app, slot("list"), []) is None
    assert len(client.calls) == 2
    assert "50" in client.calls[1]["messages"][0]["content"]


def test_recent_titles_reads_previous_weeks(tmp_path):
    for wk, t in [("2026-W49", "옛 제목"), ("2026-W50", "지난주 제목"), ("2026-W51", "이번주")]:
        d = tmp_path / wk / "0-sample"
        d.mkdir(parents=True)
        (d / "idea.json").write_text(json.dumps({"idea": {"title": t}}, ensure_ascii=False), encoding="utf-8")
    assert recent_titles(tmp_path, "2026-W51", weeks=2) == ["옛 제목", "지난주 제목"]
