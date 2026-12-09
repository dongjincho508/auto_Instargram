import pytest

from agent.config import Config
from agent.models import Bubble, Scene
from agent.quality.storyboard_gate import check_storyboard
from tests.sb_fixtures import SRC, app_with_crops, brief, good_list


@pytest.fixture
def cfg():
    return Config()


def reasons(sb, pillar="list", b=None):
    return check_storyboard(sb, app_with_crops(), Config(), pillar, b or brief(pillar))[1]


def test_good_list_passes():
    assert reasons(good_list()) == []


def test_first_scene_must_be_title():
    sb = good_list()
    sb.scenes = sb.scenes[1:]
    assert any("첫 장면" in r for r in reasons(sb))


def test_first_title_must_not_start_with_app_name():
    sb = good_list()
    sb.scenes[0].title = "샘플앱으로 약 봉투 정리"
    assert any("앱 이름" in r for r in reasons(sb))


def test_point_title_over_30_chars_fails():
    sb = good_list()
    sb.scenes[1].title = "가" * 31
    assert any("2번째 장면" in r and "title" in r for r in reasons(sb))


def test_required_field_missing():
    sb = good_list()
    sb.scenes[1] = Scene(template="table", spoken="표를 보세요.")
    assert any("rows" in r for r in reasons(sb))


def test_relate_length_window():
    chat = Scene(template="chat", hold=6.0, bubbles=[Bubble(side="right", text="엄마 약 먹었어?"),
                                                     Bubble(side="left", text="응 먹었지")])
    title = Scene(template="title", title="엄마 약 먹었냐고 물어보면 생기는 일", hold=2.0)
    sb = good_list()
    sb.scenes = [title, chat]
    assert not any("초" in r and "범위" in r for r in reasons(sb, "relate"))
    sb.scenes[1].hold = 12.0
    assert any("범위" in r for r in reasons(sb, "relate"))


def test_scene_over_four_seconds_fails():
    sb = good_list()
    sb.scenes[2].spoken = "둘째, 하루에 몇 번 먹어야 하는지 약 봉투 아래쪽 작은 글씨를 꼭 확인해서 적어 둬요."
    assert any("3번째 장면" in r and "4초" in r for r in reasons(sb))


def test_screen_scene_needs_existing_crop():
    sb = good_list()
    sb.scenes[4].crop = "missing"
    assert any("crop" in r for r in reasons(sb))


def test_news_needs_source_scene():
    assert any("출처" in r for r in reasons(good_list(), "news", brief("news", [SRC])))


def test_carousel_count_bounds_skip_relate():
    sb = good_list()
    sb.scenes[3].in_carousel = False
    sb.scenes[2].in_carousel = False
    assert any("카드뉴스" in r for r in reasons(sb))


def test_hashtags_exactly_three():
    sb = good_list()
    sb.hashtags = sb.hashtags[:2]
    assert any("해시태그" in r for r in reasons(sb))


def test_banned_and_slop_in_bubbles_and_caption():
    sb = good_list()
    sb.caption = "샘플앱이 치료를 도와요"
    rs = reasons(sb)
    assert any("치료" in r for r in rs) and any("캡션 첫 줄" in r for r in rs)


def test_total_seconds_returned():
    secs, _ = check_storyboard(good_list(), app_with_crops(), Config(), "list", brief())
    assert 15 <= secs <= 40
