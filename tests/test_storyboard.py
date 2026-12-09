from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.config import Config
from agent.models import PlanSlot
from agent.storyboard import write_storyboard
from tests.fakes import FakeClaude
from tests.sb_fixtures import app_with_crops, brief, good_list

ROOT = Path(__file__).parent.parent


@pytest.fixture
def cfg():
    return Config(skills_dir=str(ROOT / ".claude/skills"))


SLOT = PlanSlot(week="2026-W51", index=0, day="mon", app_id="sample", problem="p",
                scenario_id="s", hook_formula_hint="h", pillar="list")


def test_good_first_try(cfg):
    sb, reasons, attempts = write_storyboard(FakeClaude([good_list()]), cfg, app_with_crops(), SLOT, brief())
    assert sb is not None and reasons == [] and attempts == 1


def test_retries_with_reasons_and_previous(cfg):
    bad = good_list()
    bad.scenes[1].title = "가" * 31
    client = FakeClaude([bad, good_list()])
    sb, reasons, attempts = write_storyboard(client, cfg, app_with_crops(), SLOT, brief())
    assert sb is not None and attempts == 2
    msg = client.calls[1]["messages"][0]["content"]
    assert "2번째 장면" in msg and "가" * 31 in msg


def test_gives_up_after_max_attempts(cfg):
    bad = good_list()
    bad.hashtags = []
    client = FakeClaude([bad] * cfg.max_attempts)
    sb, reasons, attempts = write_storyboard(client, cfg, app_with_crops(), SLOT, brief())
    assert sb is None and attempts == cfg.max_attempts and any("해시태그" in r for r in reasons)


def test_extra_feedback_is_sent(cfg):
    client = FakeClaude([good_list()])
    write_storyboard(client, cfg, app_with_crops(), SLOT, brief(), feedback=["3번째 장면 title이 넘칩니다"])
    assert "3번째 장면 title이 넘칩니다" in client.calls[0]["messages"][0]["content"]


def test_typography_is_normalized(cfg):
    sb0 = good_list()
    sb0.scenes[1].body = "식전인지 — 식후인지 먼저 봐요"
    sb, _, _ = write_storyboard(FakeClaude([sb0]), cfg, app_with_crops(), SLOT, brief())
    assert "—" not in sb.scenes[1].body


def test_refusal_counts_as_attempt(cfg):
    refusal = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="x"), parsed_output=None)
    sb, reasons, attempts = write_storyboard(FakeClaude([refusal, good_list()]), cfg, app_with_crops(), SLOT, brief())
    assert sb is not None and attempts == 2


def test_system_lists_crops(cfg):
    client = FakeClaude([good_list()])
    write_storyboard(client, cfg, app_with_crops(), SLOT, brief())
    assert "alarm-card" in client.calls[0]["messages"][0]["content"]
