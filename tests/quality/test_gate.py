from pathlib import Path

from agent.quality.gate import load_common_banned


def test_reads_bullets_under_banned_heading(tmp_path):
    f = tmp_path / "voice.md"
    f.write_text("# 말투\n- 존댓말\n\n## 금지어\n- 100%\n- 무조건\n\n## 기타\n- x\n", encoding="utf-8")
    assert load_common_banned(f) == ["100%", "무조건"]


def test_missing_file_gives_empty(tmp_path):
    assert load_common_banned(tmp_path / "none.md") == []


def test_repo_voice_has_banned_words():
    assert load_common_banned(Path("brand/voice.md"))
