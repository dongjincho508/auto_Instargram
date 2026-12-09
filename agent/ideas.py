"""Idea engine: candidates per pillar, scored, machine-checked, best one picked."""
import json
from pathlib import Path

import yaml
from pydantic import BaseModel

from agent.config import Config
from agent.models import AppProfile, IdeaBrief, IdeaCandidate, PlanSlot, Source
from agent.quality.gate import load_common_banned
from agent.research import find_sources

SWIPE = Path("brand/research/swipe-2026-12.md")

PILLAR_GUIDE: dict[str, str] = {
    "news": (
        "바뀌는 생활 뉴스. '○월부터 바뀌는 ○○ N가지'처럼 시점이 있고 대상 시청자 모두에게 해당하는 변화. "
        "아래 출처 목록에 있는 사실만 쓰고, 쓴 출처의 url을 source_urls에 넣는다.\n"
        "좋은 예: '내년 1월부터 바뀌는 약국 이용법 3가지' / '설 대목 검색어, 이 날짜부터 오릅니다'\n"
        "나쁜 예: '약알림 새 기능 소개'(앱 광고) / '건강 관리가 중요한 이유'(시점 없음)"
    ),
    "list": (
        "저장각 리스트·표. 체크리스트, 비교표, 기온별 표처럼 캡처해 두고 다시 볼 자료. 숫자와 구체적인 상황을 넣는다.\n"
        "좋은 예: '기온별 옷차림 표, 캡처해 두세요' / '부모님 약 봉투에서 꼭 볼 4가지'\n"
        "나쁜 예: '옷 잘 입는 팁'(막연함) / '오늘 뭐 입지 앱 리뷰'(앱 광고)"
    ),
    "dont": (
        "하지 마세요. 많은 사람이 하는 습관을 짚고, 왜 손해인지, 대신 무엇을 하면 되는지 보여 준다. "
        "겁주기나 과장은 하지 않는다.\n"
        "좋은 예: '부모님 약, 휴대폰 알람으로 맞추지 마세요' / '점심 메뉴, 다수결로 정하지 마세요'\n"
        "나쁜 예: '이거 안 하면 큰일 납니다'(근거 없는 공포)"
    ),
    "relate": (
        "공감 5~10초. 대화창이나 '실시간 현황'처럼 짧은 상황 하나로 웃음이나 '내 얘기다'를 끌어낸다. "
        "보낼 사람이 바로 떠올라야 한다. 앱은 나오지 않아도 된다.\n"
        "좋은 예: 엄마와의 대화창 '엄마 약 먹었어?' '응' (사실 안 먹음) / '12시 직장인 메뉴 회의 실시간'\n"
        "나쁜 예: 설명이 필요한 상황, 특정인을 조롱하는 내용"
    ),
}

SCORING = """## 심사 기준 (scores에 정수로 적는다)
- share(0~30): 이걸 받을 사람이 구체적인가. share_to에 '부모님', '같은 팀 동료'처럼 적는다.
- save(0~25): 다시 볼 이유가 있는가. relate는 대신 웃음·공감의 크기로 매긴다.
- hook(0~25): 제목 첫 3초에 손해·시점·숫자 중 하나가 있는가. 제목이 앱 이름으로 시작하면 0점.
- fresh(0~10): '최근 아이디어'와 겹치지 않는가.
- app(0~10): 앱 연결(app_link)이 억지가 아닌가. relate는 10점.
점수는 냉정하게 매긴다. 평범한 아이디어는 60점대다.

## 지킬 것
- 제목(title)은 시청자의 상황·손해·시점으로 시작하고 앱 이름으로 시작하지 않는다.
- 앱에 없는 기능, 의학적 효능, 출처 없는 제도·건강 수치는 쓰지 않는다. 제도·건강 수치가 필요한 아이디어는 needs_source=true.
- 앱의 금지 표현은 쓰지 않는다.
- gist는 한 줄 요지, save_reason은 저장할 이유, app_link는 앱이 마지막에 어떻게 이어지는지.
"""


class IdeaSet(BaseModel):
    candidates: list[IdeaCandidate]


def machine_reasons(c: IdeaCandidate, app: AppProfile, pillar: str, sources: list[Source],
                    voice_path: Path = Path("brand/voice.md")) -> list[str]:
    reasons: list[str] = []
    if c.title.strip().startswith(app.name):
        reasons.append("제목이 앱 이름으로 시작합니다")
    banned = list(dict.fromkeys(app.banned_phrases + load_common_banned(voice_path)))
    for phrase in banned:
        if any(phrase in t for t in (c.title, c.gist, c.app_link)):
            reasons.append(f"금지 표현 '{phrase}'이(가) 있습니다")
    if pillar == "news" or c.needs_source:
        known = {s.url for s in sources}
        if not any(u in known for u in c.source_urls):
            reasons.append("출처 목록의 url을 하나도 쓰지 않았습니다(출처 필요)")
    return reasons


def recent_titles(runs: Path, week: str, weeks: int = 4) -> list[str]:
    dirs = sorted(p for p in Path(runs).glob("*-W*") if p.is_dir() and p.name < week)[-weeks:]
    titles: list[str] = []
    for d in dirs:
        for f in sorted(d.glob("*/idea.json")):
            try:
                titles.append(json.loads(f.read_text(encoding="utf-8"))["idea"]["title"])
            except (KeyError, ValueError, TypeError):
                continue
    return titles


def _system(cfg: Config) -> str:
    swipe = SWIPE.read_text(encoding="utf-8") if SWIPE.exists() else ""
    guides = "\n\n".join(f"### {k}\n{v}" for k, v in PILLAR_GUIDE.items())
    return ("# 인스타그램 생활 정보 계정 아이디어 기획자\n"
            "계정 콘셉트는 '생활 속 불편 해결'이다. 앱 광고가 아니라 쓸모 있는 콘텐츠를 만들고, 앱은 마지막에 해결책으로 한 번만 나온다.\n\n"
            f"## 기둥\n{guides}\n\n{SCORING}\n## 반응 좋은 쇼츠 조사\n{swipe}\n")


def _message(app: AppProfile, slot: PlanSlot, pillar: str, n: int, recent: list[str],
             sources: list[Source], feedback: list[str]) -> str:
    app_yaml = yaml.safe_dump(
        app.model_dump(mode="json", include={"name", "audience", "problems", "features", "banned_phrases", "tone"}),
        allow_unicode=True, sort_keys=False)
    msg = (f"## 기둥: {pillar}\n{PILLAR_GUIDE[pillar]}\n\n## 앱\n```yaml\n{app_yaml}```\n"
           f"## 이번 칸에서 다룰 불편(참고)\n{slot.problem}\n\n"
           f"## 최근 아이디어(겹치지 않게)\n" + ("\n".join(f"- {t}" for t in recent) or "- 없음") + "\n\n")
    if sources:
        msg += "## 출처 목록\n" + "\n".join(f"- {s.url} | {s.title} | \"{s.quote}\"" for s in sources) + "\n\n"
    msg += f"아이디어 후보 {n}개를 만들고 각각 심사 기준대로 점수를 매기세요.\n"
    if feedback:
        msg += "\n## 이전 후보가 탈락한 이유 (모두 피해서 새로 만드세요)\n" + "\n".join(f"- {f}" for f in feedback) + "\n"
    return msg


def _candidates(client, cfg: Config, system: str, message: str) -> list[IdeaCandidate]:
    resp = client.beta.messages.parse(
        model=cfg.model,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium"},
        cache_control={"type": "ephemeral"},
        system=system,
        messages=[{"role": "user", "content": message}],
        output_format=IdeaSet,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return []
    return list(resp.parsed_output.candidates)


def pick_idea(client, cfg: Config, app: AppProfile, slot: PlanSlot, recent: list[str]) -> IdeaBrief | None:
    pillar = slot.pillar
    downgraded = False
    sources: list[Source] = []
    if pillar == "news":
        sources = find_sources(client, cfg, f"{app.audience} 관련 최근 생활 제도·일정 변화")
        if not sources:
            pillar, downgraded = "list", True
    system = _system(cfg)
    rejected: list[tuple[IdeaCandidate, str]] = []
    feedback: list[str] = []
    for _ in range(1 + cfg.idea_retries):
        passing: list[IdeaCandidate] = []
        for c in _candidates(client, cfg, system, _message(app, slot, pillar, cfg.idea_candidates,
                                                             recent, sources, feedback)):
            reasons = machine_reasons(c, app, pillar, sources)
            if c.total < cfg.idea_pass:
                reasons.append(f"심사 점수 {c.total}점이 기준 {cfg.idea_pass}점 미만입니다")
            if reasons:
                rejected.append((c, "; ".join(reasons)))
                feedback.append(f"'{c.title}': {'; '.join(reasons)}")
            else:
                passing.append(c)
        if passing:
            best = max(passing, key=lambda c: c.total)
            rejected += [(c, "더 높은 점수의 후보가 있습니다") for c in passing if c is not best]
            used = [s for s in sources if s.url in best.source_urls]
            return IdeaBrief(pillar=pillar, idea=best, sources=used, rejected=rejected, downgraded=downgraded)
    return None
