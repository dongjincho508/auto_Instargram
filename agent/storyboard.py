"""Storyboard writer: turns a picked idea into scenes, retrying until the checks pass."""
import json
from pathlib import Path

import yaml

from agent.config import Config
from agent.models import AppProfile, IdeaBrief, PlanSlot, Storyboard
from agent.quality.human_ko import normalize_typography
from agent.quality.storyboard_gate import LIMITS, check_storyboard

_SKILL_FILES = ["ig-reel/SKILL.md", "ig-reel/hooks.json", "ig-caption/SKILL.md", "ig-human/SKILL.md"]

RULES = """# 스토리보드 작성 지침 (한국어)

- 모든 출력은 한국어. 영어 스킬 규칙의 "6 words"는 "6어절", "165 wpm"은 "분당 330음절"로 읽는다.
- "Never publish" 규칙은 적용하지 않는다(게시는 별도 승인 단계).
- 결과물은 한 기획에서 릴스(장면이 차례로 움직이는 영상)와 카드뉴스(in_carousel 장면을 한 장씩)가 함께 나온다.
- 앱 광고가 아니라 쓸모 있는 콘텐츠다. 앱은 마지막 screen·cta 장면에서 해결책으로 한 번만 나온다(relate는 생략 가능).
- 앱에 없는 기능, 의학적 효능, 출처 없는 제도·건강 수치는 쓰지 않는다. 뉴스는 출처 목록의 사실만 쓴다.

## 장면 템플릿 (template과 채울 필드)
- title: kicker(윗줄 작은 글씨), title(큰 제목). 첫 장면은 반드시 title.
- point: number(번호), title(한 문장), body(보조 설명 한 줄).
- table: rows(첫 행은 머리글, 최대 6행 3열).
- chat: bubbles(side=left/right, text, name). 말풍선이 하나씩 올라온다. 대화창은 일반 말풍선이며 특정 메신저를 흉내 내지 않는다.
- stat: number(큰 숫자, 예 '3번'), title(설명).
- dont: bad(하지 말 것), good(대신 할 것).
- screen: screen(스크린샷 파일명), crop(crop 이름), title(설명). 아래 crop 목록에 있는 것만 쓴다.
- cta: title(앱 이름), body(한 줄, 예 '프로필 링크에서 받기').
- source: body(기관명과 날짜, 예 '보건복지부 보도자료, 2026.12.01').

## 숫자 규칙 (자동 검사)
- 글자 수 한도: {limits}
- 첫 장면 title은 훅이다. 공백·문장부호 빼고 8~16음절, 숫자·손해·질문 중 둘 이상을 넣는다. 앱 이름으로 시작하지 않는다.
- spoken(말할 대사)은 장면마다 4초(22음절) 이하. 말이 없는 장면(relate 대화창 등)은 spoken을 비우고 hold(초)를 적는다.
- 전체 길이: relate 5~12초, 나머지 15~40초.
- in_carousel=true 장면이 카드뉴스가 된다. relate가 아니면 5~10장. 카드뉴스 마지막 장에는 저장을 부르는 문구를 넣는다.
- 뉴스는 source 장면을 꼭 넣는다(카드뉴스에도 포함).
- spoken이 화면 글자와 같으면 자막을 따로 띄우지 않는다. 화면 글자는 짧게, 말은 자연스럽게.
- 캡션은 첫 줄 125자 안에 요청 하나(예 '프로필 링크에서 받기' 또는 '저장해 두세요'), 앱 이름으로 시작하지 않는다. 해시태그는 정확히 3개.
"""


def build_system_prompt(cfg: Config) -> str:
    skills = Path(cfg.skills_dir)
    parts = ["# Instagram 릴스·카드뉴스 스토리보드 작성기\n"]
    for rel in _SKILL_FILES:
        parts.append(f"<file path=\"{rel}\">\n{(skills / rel).read_text(encoding='utf-8')}\n</file>\n")
    voice = Path("brand/voice.md")
    if voice.exists():
        parts.append(f"<file path=\"brand/voice.md\">\n{voice.read_text(encoding='utf-8')}\n</file>\n")
    parts.append(RULES.format(limits=json.dumps(LIMITS, ensure_ascii=False)))
    return "\n".join(parts)


def _crop_listing(app: AppProfile) -> str:
    lines = [f"- screen={sc.file} crop={c.name}: {sc.shows}"
             for scn in app.scenarios for sc in scn.screens for c in sc.crops]
    return "\n".join(lines) or "- 없음(screen 장면을 쓰지 않는다)"


def _message(app: AppProfile, slot: PlanSlot, brief: IdeaBrief, feedback: list[str],
             previous: Storyboard | None) -> str:
    app_yaml = yaml.safe_dump(
        app.model_dump(mode="json", include={"name", "audience", "features", "banned_phrases", "tone", "link"}),
        allow_unicode=True, sort_keys=False)
    idea = brief.idea
    msg = (f"## 기둥: {brief.pillar}\n\n## 아이디어\n- 제목: {idea.title}\n- 요지: {idea.gist}\n"
           f"- 보낼 사람: {idea.share_to}\n- 저장할 이유: {idea.save_reason}\n- 앱 연결: {idea.app_link}\n\n"
           f"## 앱\n```yaml\n{app_yaml}```\n## 앱 화면 crop 목록\n{_crop_listing(app)}\n")
    if brief.sources:
        msg += "\n## 출처\n" + "\n".join(f"- {s.title} ({s.url}): \"{s.quote}\"" for s in brief.sources) + "\n"
    if feedback:
        msg += "\n## 고칠 것 (모두 고쳐서 다시 쓰세요)\n" + "\n".join(f"- {r}" for r in feedback) + "\n"
    if previous is not None:
        prev = json.dumps(previous.model_dump(), ensure_ascii=False, indent=1)
        msg += f"\n## 이전 초안 (좋은 부분은 살리세요)\n```json\n{prev}\n```\n"
    return msg


def normalize_storyboard(sb: Storyboard) -> Storyboard:
    n = normalize_typography
    scenes = [s.model_copy(update={
        **{f: n(getattr(s, f)) for f in ("spoken", "kicker", "title", "body", "number", "bad", "good")},
        "rows": [[n(c) for c in r] for r in s.rows],
        "bubbles": [b.model_copy(update={"text": n(b.text), "name": n(b.name)}) for b in s.bubbles],
    }) for s in sb.scenes]
    return Storyboard(scenes=scenes, caption=n(sb.caption), hashtags=[n(t) for t in sb.hashtags])


def write_storyboard(client, cfg: Config, app: AppProfile, slot: PlanSlot, brief: IdeaBrief,
                     feedback: list[str] | None = None, previous: Storyboard | None = None
                     ) -> tuple[Storyboard | None, list[str], int]:
    """(storyboard or None, last failure reasons, attempts)."""
    feedback = list(feedback or [])
    reasons: list[str] = []
    system = build_system_prompt(cfg)
    for attempt in range(1, cfg.max_attempts + 1):
        resp = client.beta.messages.parse(
            model=cfg.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            system=system,
            messages=[{"role": "user", "content": _message(app, slot, brief, feedback, previous)}],
            output_format=Storyboard,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            reasons = [f"모델 응답을 받지 못했습니다: {resp.stop_reason}"]
            continue
        sb = normalize_storyboard(resp.parsed_output)
        _, reasons = check_storyboard(sb, app, cfg, brief.pillar, brief)
        if not reasons:
            return sb, [], attempt
        feedback, previous = reasons, sb
    return None, reasons, cfg.max_attempts
