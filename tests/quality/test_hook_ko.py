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
