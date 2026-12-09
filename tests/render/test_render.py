from pathlib import Path

import pytest
from PIL import Image

from agent.compose import probe
from agent.models import Bubble, Scene, Storyboard
from agent.render.page import build_page
from agent.render.motion import Overflow, render_carousel, render_reel
from tests.sb_fixtures import app_with_crops, good_list


def short(*scenes):
    return Storyboard(scenes=list(scenes), caption="c", hashtags=["#a", "#b", "#c"])


TITLE = Scene(template="title", kicker="저장해 두세요", title="약 봉투, 매번 헷갈리시죠?", spoken="약 봉투, 매번 헷갈리시죠?")
POINT = Scene(template="point", number="1", title="복용 시간부터 확인", body="식전인지 식후인지 먼저 봐요", spoken="첫째, 식전인지 식후인지 봐요.")
CHAT = Scene(template="chat", hold=2.0, bubbles=[Bubble(side="right", text="엄마 약 먹었어?"),
                                                 Bubble(side="left", text="응 먹었지", name="엄마")])


def test_page_has_one_section_per_scene(tmp_path):
    sb = good_list()
    html = build_page(sb, app_with_crops(), [0, 1, 2, 3, 4, 5], 6.0, "reel", tmp_path)
    assert html.count('<section class="scene') == len(sb.scenes)
    assert "--brand" in html


def test_reel_renders_expected_duration(tmp_path):
    out = render_reel(short(TITLE, POINT, CHAT), app_with_crops(), [0, 1.0, 2.0], 3.0, tmp_path / "r.mp4")
    info = probe(out)
    assert (info["width"], info["height"]) == (1080, 1920)
    assert abs(info["duration"] - 3.0) < 0.1


def test_frames_change_between_scenes(tmp_path):
    from agent.render.motion import grab_frames
    frames = grab_frames(short(TITLE, POINT), app_with_crops(), [0, 1.0], 2.0, tmp_path, times=[0.9, 1.9])
    assert frames[0] != frames[1]


def test_long_unbroken_korean_word_is_caught(tmp_path):
    bad = TITLE.model_copy(update={"title": "가" * 40})
    with pytest.raises(Overflow) as e:
        render_reel(short(bad, POINT), app_with_crops(), [0, 1.0], 2.0, tmp_path / "r.mp4")
    assert e.value.items[0]["field"] == "title" and e.value.items[0]["scene"] == 0


def test_mixed_latin_digits_wrap_inside_box(tmp_path):
    odd = POINT.model_copy(update={"body": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})
    render_reel(short(TITLE, odd), app_with_crops(), [0, 1.0], 2.0, tmp_path / "r.mp4")  # no Overflow


def test_carousel_writes_one_png_per_slide(tmp_path):
    sb = good_list()
    sb.scenes[2].in_carousel = False
    paths = render_carousel(sb, app_with_crops(), tmp_path / "c")
    assert len(paths) == len(sb.scenes) - 1
    assert all(Image.open(p).size == (1080, 1350) for p in paths)


def test_screen_scene_uses_crop(tmp_path):
    sb = good_list()
    build_page(sb, app_with_crops(), [0, 1, 2, 3, 4, 5], 6.0, "reel", tmp_path)
    crops = list(tmp_path.glob("crop-*.png"))
    assert crops and Image.open(crops[0]).width >= 900


def test_long_stat_number_shrinks_instead_of_overflowing(tmp_path):
    stat = Scene(template="stat", number="하루 12번까지", title="설명", spoken="설명")
    render_carousel(short(TITLE, stat, POINT, POINT, POINT), app_with_crops(), tmp_path / "c")  # no Overflow


def _crowded_chat(title=""):
    text = "이건 스물네 글자쯤 되는 꽤 긴 말풍선 문장입니다"[:24]
    return Scene(template="chat", title=title, hold=2.0,
                 bubbles=[Bubble(side="left" if k % 2 else "right", text=text) for k in range(6)])


def test_scene_that_spills_out_of_stage_is_caught(tmp_path):
    title = "대화가 길어지면"
    with pytest.raises(Overflow) as e:
        render_carousel(short(TITLE, _crowded_chat(title), POINT, POINT, POINT), app_with_crops(), tmp_path / "c")
    assert {"scene": 1, "field": "scene"} in e.value.items
    assert {"scene": 1, "field": "title"} not in e.value.items
