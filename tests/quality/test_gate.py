import json
from pathlib import Path

import pytest

from agent.config import Config, load_apps
from agent.models import ReelDraft
from agent.quality.gate import run_gate

FIX = Path(__file__).parent.parent / "fixtures" / "drafts"
APPS = load_apps(Path(__file__).parent.parent.parent / "apps")


def load_draft(name):
    return ReelDraft(**json.loads((FIX / name).read_text(encoding="utf-8")))


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture
def pickit():
    return APPS["pickit"]


@pytest.fixture
def drugalert():
    return APPS["drugalert"]


def test_good_draft_passes(cfg, pickit):
    r = run_gate(load_draft("good.json"), pickit, cfg)
    assert r.passed, r.reasons
    assert r.hook_score >= 50 and 15 <= r.total_seconds <= 45


def test_banned_phrase_reported(cfg, drugalert):
    r = run_gate(load_draft("banned.json"), drugalert, cfg)
    assert not r.passed and any("치료" in x for x in r.reasons)


def test_hook_mismatch_reported(cfg, pickit):
    d = load_draft("good.json")
    d.beats[0].spoken = "다른 문장"
    assert any("훅" in x for x in run_gate(d, pickit, cfg).reasons)


def test_common_banned_word_from_voice(cfg, pickit):
    d = load_draft("good.json")
    d.caption += " 100% 만족"
    r = run_gate(d, pickit, cfg)
    assert not r.passed and any("100%" in x for x in r.reasons)


def test_app_banned_in_on_screen(cfg, pickit):
    d = load_draft("good.json")
    d.beats[2].on_screen = "맛집 보장"
    assert any("맛집 보장" in x for x in run_gate(d, pickit, cfg).reasons)


def test_slop_reported(cfg, pickit):
    d = load_draft("good.json")
    d.beats[3].spoken += " 혁신적인 앱이에요"
    assert any("혁신적인" in x for x in run_gate(d, pickit, cfg).reasons)


def test_hashtag_count(cfg, pickit):
    d = load_draft("good.json")
    d.hashtags = ["#a", "#b"]
    assert any("해시태그" in x for x in run_gate(d, pickit, cfg).reasons)


def test_hook_count_and_chosen_range(cfg, pickit):
    d = load_draft("good.json")
    d.hooks = d.hooks[:2]
    assert any("훅 후보" in x for x in run_gate(d, pickit, cfg).reasons)
    d = load_draft("good.json")
    d.chosen = 7
    r = run_gate(d, pickit, cfg)
    assert not r.passed and any("chosen" in x or "선택" in x for x in r.reasons)


def test_low_hook_score(cfg, pickit):
    d = load_draft("good.json")
    d.hooks[0].spoken = "점심"
    d.beats[0].spoken = "점심"
    assert any("훅 점수" in x for x in run_gate(d, pickit, cfg).reasons)


def test_does_not_mutate_and_normalizes(cfg, pickit):
    d = load_draft("good.json")
    d.caption = d.caption.replace(". ", " — ", 1)
    before = d.model_dump()
    r = run_gate(d, pickit, cfg)
    assert d.model_dump() == before
    assert r.passed, r.reasons


def test_first_beat_on_screen_must_match_hook(cfg, pickit):
    d = load_draft("good.json")
    d.beats[0].on_screen = "다른 자막"
    assert any("첫 비트의 자막" in x for x in run_gate(d, pickit, cfg).reasons)


def test_normalize_draft_is_public_and_cleans_text(cfg, pickit):
    from agent.quality.gate import normalize_draft
    d = load_draft("good.json")
    d.caption = "가\u200b나 \u2014 \u201c다\u201d"
    n = normalize_draft(d)
    assert not any(c in n.caption for c in "\u200b\u2014\u201c\u201d")
    assert d.caption != n.caption


def test_normalize_keeps_beat_visuals():
    from agent.models import Beat, Card
    from agent.quality.gate import normalize_draft
    d = load_draft("good.json")
    d.beats[1] = Beat(spoken="a — b", on_screen="c", screen=2,
                      card=Card(style="list", title="제목 — 하나", items=["“항목”"]), scene="hands")
    n = normalize_draft(d).beats[1]
    assert n.screen == 2 and n.scene == "hands"
    assert "—" not in n.card.title and "“" not in n.card.items[0]


def test_format_requirements():
    from agent.models import Card
    from agent.quality.gate import format_reasons
    d = load_draft("good.json")
    assert any("compare 카드" in r for r in format_reasons(d, "compare", 3))
    d.beats[1].card = Card(style="compare", title="비교", items=["전", "후"])
    assert format_reasons(d, "compare", 3) == []
    assert any("scene" in r for r in format_reasons(d, "scene", 3))
    d.beats[1].card = Card(style="list", title="가" * 40, items=["나" * 30])
    reasons = format_reasons(d, "demo", 3)
    assert any("카드 제목" in r for r in reasons) and any("카드 항목" in r for r in reasons)
