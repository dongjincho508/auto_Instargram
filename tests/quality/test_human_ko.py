from agent.quality.human_ko import find_slop, normalize_typography


def test_normalize_typography():
    assert normalize_typography("좋아요—정말​ “진짜”") == '좋아요, 정말 "진짜"'


def test_normalize_other_marks():
    assert normalize_typography("a–b… ‘c’ ﻿") == "a-b... 'c'"


def test_find_slop():
    assert "혁신적인" in find_slop("혁신적인 앱")
    assert find_slop("평범한 문장") == []
