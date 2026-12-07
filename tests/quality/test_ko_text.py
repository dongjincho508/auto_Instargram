import pytest

from agent.quality.ko_text import eojeol_count, speak_seconds, syllables


def test_hangul_syllables():
    assert syllables("부모님 약 드셨는지") == 8


def test_punctuation_ignored():
    assert syllables("전화하세요?!") == 5


def test_number_reading():
    assert syllables("4,200원") == 5


def test_ten():
    assert syllables("10일") == 2


def test_single_digit():
    assert syllables("4") == 1


def test_clock_time():
    assert syllables("8:00") == 3
    assert syllables("12:30") == 3


def test_english_word():
    assert syllables("Point-Clock 앱") == 5


def test_man_won():
    assert syllables("4만 원") == 3


def test_man_group():
    assert syllables("12,000") == 3  # 만이천
    assert syllables("35,000원") == 5  # 삼만오천 + 원


def test_eok_group():
    assert syllables("100,000,000") == 2  # 일억
    assert syllables("250,000,000") == 5  # 이억오천만


def test_speak_seconds():
    assert speak_seconds("가" * 55, spm=330) == pytest.approx(10.0)


def test_eojeol():
    assert eojeol_count("약 먹는 거 깜빡했어요") == 4
    assert eojeol_count("   ") == 0
