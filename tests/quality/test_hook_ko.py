from agent.quality.hook_ko import score_hook


def test_good_korean_hooks_pass():
    assert score_hook("부모님 약 드셨는지 매번 전화하세요?")[0] >= 50
    assert score_hook("약 먹는 거 깜빡해서 4만 원 날린 적 있으세요?")[0] >= 70


def test_generic_hook_fails():
    assert score_hook("좋은 앱을 소개합니다.")[0] < 50


def test_slop_penalty():
    base = score_hook("매번 메뉴 고민하세요?")[0]
    assert score_hook("매번 메뉴 고민하세요? 혁신적인")[0] <= base - 20 + 1


def test_breakdown_keys_and_length_penalty():
    _, parts = score_hook("가" * 40)
    assert set(parts) == {"LENGTH", "SPECIFIC", "ADDRESS", "STAKES", "CURIOSITY"}
    assert parts["LENGTH"] == 0


def test_korean_count_words_are_specific():
    assert score_hook("하루 세 번 약, 또 잊으셨죠?")[1]["SPECIFIC"] == 1
    assert score_hook("두 알 남았는데 몰라요")[1]["SPECIFIC"] == 1
    assert score_hook("세상에 이런 일이")[1]["SPECIFIC"] == 0


def test_polite_question_endings_address_viewer():
    for hook in ["하루 세 번 약, 또 잊으셨죠?", "점심 메뉴 정하셨나요", "다들 그렇잖아요"]:
        assert score_hook(hook)[1]["ADDRESS"] == 1


def test_real_first_run_hook_now_passes():
    # From the 2026-W50 run: scored 60 before Korean numerals and "~셨죠?" counted.
    assert score_hook("하루 세 번 약, 또 잊으셨죠?")[0] >= 90


def test_length_band_matches_three_seconds():
    _, parts = score_hook("가" * 16)
    assert parts["LENGTH"] == 1
    _, parts = score_hook("가" * 18)
    assert parts["LENGTH"] < 1
