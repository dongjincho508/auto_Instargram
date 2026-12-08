from PIL import Image

from agent.models import Card
from agent.record.cards import DEFAULT_BRAND, brand_color, card_frame, fit_text, scene_frame, wrap, font


def test_brand_color_from_icon():
    icon = Image.new("RGB", (64, 64), (230, 150, 50))
    r, g, b = brand_color(icon)
    assert r > 200 and 120 < g < 180 and b < 80
    assert brand_color(Image.new("RGB", (64, 64), "white")) == DEFAULT_BRAND
    assert brand_color(None) == DEFAULT_BRAND


def test_wrap_breaks_on_spaces_and_long_words():
    f = font(60)
    lines = wrap("처방전 보고 알람 세 개 직접 맞추기", f, 400)
    assert len(lines) > 1 and all(f.getlength(l) <= 400 for l in lines)
    assert "".join(wrap("가" * 50, f, 300)) == "가" * 50


def test_fit_text_shrinks_to_fit():
    f, lines = fit_text("아주 긴 문장 " * 10, 100, 700, 3)
    assert len(lines) <= 3 and f.size < 100


def test_every_card_style_renders_full_frame():
    for card in [Card(style="statement", title="한 문장"),
                 Card(style="list", title="세 가지", items=["하나", "둘", "셋"]),
                 Card(style="compare", title="비교", items=["전", "후"]),
                 Card(style="quiz", title="질문?", items=["A안", "B안"])]:
        img = card_frame(card, (40, 100, 220))
        assert img.size == (1080, 1920)
        assert img.getpixel((540, 300)) == (255, 255, 255)  # white panel


def test_scene_frame_fills_and_darkens_bottom():
    img = scene_frame(Image.new("RGB", (768, 1408), (200, 200, 200)))
    assert img.size == (1080, 1920)
    assert sum(img.getpixel((540, 1900))) < sum(img.getpixel((540, 300)))
