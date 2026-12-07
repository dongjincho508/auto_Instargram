import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.config import Config, load_apps
from agent.models import PlanSlot, ReelDraft
from agent.scriptwriter import ScriptRefused, build_system_prompt, draft_reel, write_reel

ROOT = Path(__file__).parent.parent
FIX = Path(__file__).parent / "fixtures" / "drafts"
APPS = load_apps(ROOT / "apps")


def good_draft():
    return ReelDraft(**json.loads((FIX / "good.json").read_text(encoding="utf-8")))


def bad_draft():
    d = good_draft()
    long = "점심 메뉴를 고르다가 아무것도 못 정하고 한참을 허비한 적이 정말 많이 있으세요"
    d.hooks[0].spoken = long
    d.beats[0].spoken = long
    return d


class FakeClient:
    def __init__(self, items):
        self.items = list(items)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        item = self.items[len(self.calls) - 1]
        if isinstance(item, SimpleNamespace):
            return item
        return SimpleNamespace(stop_reason="end_turn", stop_details=None, parsed_output=item)


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture
def pickit():
    return APPS["pickit"]


@pytest.fixture
def slot():
    return PlanSlot(
        week="2026-W50", index=0, day="mon", app_id="pickit",
        problem=APPS["pickit"].problems[0], scenario_id="", hook_formula_hint="질문형",
    )


def test_retries_with_feedback_until_pass(cfg, pickit, slot):
    fake = FakeClient([bad_draft(), good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert gate.passed and attempts == 2 and draft is not None
    assert "3초를 넘습니다" in fake.calls[1]["messages"][0]["content"]
    assert "3초를 넘습니다" not in fake.calls[0]["messages"][0]["content"]


def test_gives_up_after_max_attempts(cfg, pickit, slot):
    draft, gate, attempts = write_reel(FakeClient([bad_draft()] * 3), cfg, pickit, slot)
    assert draft is None and attempts == 3 and not gate.passed


def test_system_prompt_is_stable(cfg):
    assert build_system_prompt(cfg) == build_system_prompt(cfg)
    p = build_system_prompt(cfg)
    assert "6어절" in p and "분당 330음절" in p and "프로필 링크" in p
    assert "# " in p and "hooks" in p.lower()


def test_refusal_counts_as_failed_attempt(cfg, pickit, slot):
    refusal = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"), parsed_output=None)
    fake = FakeClient([refusal, good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert gate.passed and attempts == 2
    assert "모델이 거절했습니다" in fake.calls[1]["messages"][0]["content"]


def test_all_refusals_fail(cfg, pickit, slot):
    refusal = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="x"), parsed_output=None)
    draft, gate, attempts = write_reel(FakeClient([refusal] * 3), cfg, pickit, slot)
    assert draft is None and attempts == 3 and not gate.passed
    assert gate.reasons == ["모델이 거절했습니다: x"]


def test_draft_reel_raises_and_call_shape(cfg, pickit, slot):
    refusal = SimpleNamespace(stop_reason="refusal", stop_details="d", parsed_output=None)
    with pytest.raises(ScriptRefused):
        draft_reel(FakeClient([refusal]), cfg, pickit, slot, [])
    fake = FakeClient([good_draft()])
    draft_reel(fake, cfg, pickit, slot, ["이유A"])
    kw = fake.calls[0]
    assert kw["model"] == cfg.model and kw["max_tokens"] == 16000
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["cache_control"] == {"type": "ephemeral"}
    assert kw["output_format"] is ReelDraft
    msg = kw["messages"][0]["content"]
    assert "id: pickit" in msg and slot.problem in msg and "시나리오 없음" in msg and "- 이유A" in msg


def test_message_includes_scenario_shows(cfg, slot):
    app = APPS["dasion"]
    sc = app.scenarios[0]
    s = slot.model_copy(update={"app_id": app.id, "scenario_id": sc.id})
    fake = FakeClient([good_draft()])
    draft_reel(fake, cfg, app, s, [])
    assert sc.shows in fake.calls[0]["messages"][0]["content"]


def test_missing_parsed_output_is_failed_attempt(cfg, pickit, slot):
    trunc = SimpleNamespace(stop_reason="max_tokens", stop_details=None, parsed_output=None)
    fake = FakeClient([trunc, good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert gate.passed and attempts == 2
    assert "모델 응답을 읽지 못했습니다: max_tokens" in fake.calls[1]["messages"][0]["content"]


def test_write_reel_returns_normalized_draft(cfg, pickit, slot):
    d = good_draft()
    d.caption = "가\u200b나 \u2014 \u201c다\u201d"
    draft, gate, _ = write_reel(FakeClient([d]), cfg, pickit, slot)
    assert gate.passed, gate.reasons
    assert not any(c in draft.caption for c in "\u200b\u2014\u201c\u201d")


def test_retry_feeds_back_banned_phrase_reason(cfg, pickit, slot):
    d = good_draft()
    banned = pickit.banned_phrases[0]
    d.caption = f"{d.caption} {banned}"
    fake = FakeClient([d, good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert attempts == 2 and gate.passed
    assert f"금지 표현 '{banned}'" in fake.calls[1]["messages"][0]["content"]


def test_retry_feeds_back_too_many_eojeol_reason(cfg, pickit, slot):
    d = good_draft()
    d.beats[1].on_screen = "하나 둘 셋 넷 다섯 여섯 일곱"
    fake = FakeClient([d, good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert attempts == 2 and gate.passed
    assert "6어절을 넘습니다" in fake.calls[1]["messages"][0]["content"]
