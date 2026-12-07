from agent.models import Beat
from agent.quality.beats_ko import check_beats


def test_long_hook_flagged():
    beats = [Beat(spoken="가" * 20, on_screen="훅"), *[Beat(spoken="나" * 10, on_screen="본문")] * 5]
    _, reasons = check_beats(beats, 330, 15, 45)
    assert any("3초를 넘습니다" in r for r in reasons)


def test_too_many_eojeol_flagged():
    beats = [Beat(spoken="짧은 훅", on_screen="하나 둘 셋 넷 다섯 여섯 일곱")]
    assert any("6어절" in r for r in check_beats(beats, 330, 0, 999)[1])


def test_loop_detected():
    beats = [Beat(spoken="약 깜빡하세요?", on_screen="약 깜빡?"), Beat(spoken="이제 약 깜빡 안 해요", on_screen="끝")]
    assert not any("루프" in r for r in check_beats(beats, 330, 0, 999)[1])


def test_missing_loop_and_total_range():
    beats = [Beat(spoken="약 깜빡하세요?", on_screen="a"), Beat(spoken="끝났어요", on_screen="b")]
    total, reasons = check_beats(beats, 330, 15, 45)
    assert any("루프" in r for r in reasons)
    assert any("범위를 벗어납니다" in r for r in reasons)
    assert total > 0


def test_long_beat_flagged():
    beats = [Beat(spoken="가", on_screen="a"), Beat(spoken="나" * 30, on_screen="b")]
    assert any("2번째 비트가" in r and "4초를 넘습니다" in r for r in check_beats(beats, 330, 0, 999)[1])
