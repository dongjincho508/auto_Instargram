"""Storyboard test helpers."""
from agent.models import (AppProfile, Crop, IdeaBrief, IdeaCandidate, Scenario, Scene, Screen,
                          Source, Storyboard)


def app_with_crops() -> AppProfile:
    return AppProfile(
        id="sample", name="샘플앱", package="p", audience="직장인", problems=["p"], features=["f"],
        banned_phrases=["치료"], tone="t", music_mood="calm", link="https://x.y",
        scenarios=[Scenario(id="s", kind="screens", file="assets/screens/drugalert", shows="s",
                            screens=[Screen(file="01-alarm.png", shows="알람",
                                            crops=[Crop(name="alarm-card", x=60, y=420, w=960, h=900)])])])


def brief(pillar="list", sources=()) -> IdeaBrief:
    return IdeaBrief(pillar=pillar, sources=list(sources), idea=IdeaCandidate(
        title="t", gist="g", share_to="s", save_reason="r", app_link="a", needs_source=False,
        scores={"share": 30, "save": 20, "hook": 20, "fresh": 5, "app": 5}))


SRC = Source(url="https://a.go.kr/1", title="복지부", quote="1월부터 시행")


def good_list() -> Storyboard:
    """A list storyboard that passes every check (about 20 seconds, 6 carousel slides)."""
    return Storyboard(
        caption="부모님 약 봉투, 이 네 가지만 보면 됩니다.\n\n저장해 두고 약 받을 때마다 꺼내 보세요.",
        hashtags=["#부모님약", "#복약관리", "#약봉투"],
        scenes=[
            Scene(template="title", kicker="저장해 두세요", title="약 봉투, 매번 헷갈리시죠?",
                  spoken="약 봉투, 매번 헷갈리시죠?"),
            Scene(template="point", number="1", title="복용 시간부터 확인", body="식전인지 식후인지 먼저 봐요",
                  spoken="첫째, 식전인지 식후인지 먼저 봐요."),
            Scene(template="point", number="2", title="하루 몇 번인지 확인", body="세 번인지 두 번인지 적어 둬요",
                  spoken="둘째, 하루 몇 번인지 적어 둬요."),
            Scene(template="point", number="3", title="며칠 분인지 확인", body="남은 날짜를 달력에 표시해요",
                  spoken="셋째, 며칠 분인지 달력에 표시해요."),
            Scene(template="screen", screen="01-alarm.png", crop="alarm-card", title="시간 맞춰 알려 줘요",
                  spoken="이 시간들을 알람으로 맞춰 두면 편해요."),
            Scene(template="cta", title="샘플앱", body="프로필 링크에서 받기",
                  spoken="약 봉투 고민, 프로필 링크에서 덜어 보세요."),
        ])
