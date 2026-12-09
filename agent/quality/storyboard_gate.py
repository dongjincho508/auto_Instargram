"""Checks a storyboard before it is voiced and rendered."""
from pathlib import Path

from agent.config import Config
from agent.models import AppProfile, IdeaBrief, Scene, Storyboard
from agent.quality.gate import load_common_banned
from agent.quality.hook_ko import score_hook
from agent.quality.human_ko import find_slop
from agent.quality.ko_text import speak_seconds

DEFAULT_HOLD = 1.5
SCENE_MAX_SECONDS = 4.0

# Character limits per template and field. table/chat limits are per cell / per bubble.
LIMITS: dict[str, dict[str, int]] = {
    "title": {"kicker": 12, "title": 24},
    "point": {"title": 30, "body": 40},
    "stat": {"number": 8, "title": 24},
    "dont": {"bad": 30, "good": 30},
    "table": {"cell": 12, "rows": 6, "cols": 3},
    "chat": {"bubble": 24, "min": 2, "max": 6},
    "screen": {"title": 24},
    "cta": {"title": 16, "body": 24},
    "source": {"body": 60},
}

REQUIRED: dict[str, tuple[str, ...]] = {
    "title": ("title",), "point": ("title",), "stat": ("number", "title"), "dont": ("bad", "good"),
    "table": ("rows",), "chat": ("bubbles",), "screen": ("screen", "crop"), "cta": ("title",),
    "source": ("body",),
}


def scene_seconds(scene: Scene, spm: int) -> float:
    return speak_seconds(scene.spoken, spm) if scene.spoken.strip() else (scene.hold or DEFAULT_HOLD)


def _texts(sb: Storyboard) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for i, s in enumerate(sb.scenes, start=1):
        where = f"{i}번째 장면"
        for field in ("spoken", "kicker", "title", "body", "number", "bad", "good"):
            if getattr(s, field):
                out.append((f"{where} {field}", getattr(s, field)))
        out += [(f"{where} 표", c) for row in s.rows for c in row]
        out += [(f"{where} 말풍선", b.text) for b in s.bubbles]
    out.append(("캡션", sb.caption))
    out += [(f"해시태그 {i}", t) for i, t in enumerate(sb.hashtags, start=1)]
    return out


def _limit_reasons(i: int, s: Scene, app: AppProfile) -> list[str]:
    where = f"{i}번째 장면({s.template})"
    lim = LIMITS[s.template]
    reasons = [f"{where}에 {f}가 비어 있습니다" for f in REQUIRED[s.template] if not getattr(s, f)]
    for field in ("kicker", "title", "body", "number", "bad", "good"):
        if field in lim and len(getattr(s, field)) > lim[field]:
            reasons.append(f"{where} {field}가 {len(getattr(s, field))}자입니다. {lim[field]}자 이하로 줄이세요")
    if s.template == "table":
        if len(s.rows) > lim["rows"] or any(len(r) > lim["cols"] for r in s.rows):
            reasons.append(f"{where} 표는 최대 {lim['rows']}행 {lim['cols']}열입니다")
        for c in (c for r in s.rows for c in r):
            if len(c) > lim["cell"]:
                reasons.append(f"{where} 표 칸 '{c}'가 {len(c)}자입니다. {lim['cell']}자 이하로 줄이세요")
    if s.template == "chat":
        if not lim["min"] <= len(s.bubbles) <= lim["max"]:
            reasons.append(f"{where} 말풍선은 {lim['min']}~{lim['max']}개여야 합니다")
        for b in s.bubbles:
            if len(b.text) > lim["bubble"]:
                reasons.append(f"{where} 말풍선 '{b.text}'가 {len(b.text)}자입니다. {lim['bubble']}자 이하로 줄이세요")
    if s.template == "screen" and s.screen:
        crops = {(sc.file, c.name) for scn in app.scenarios for sc in scn.screens for c in sc.crops}
        if (s.screen, s.crop) not in crops:
            reasons.append(f"{where}의 화면 '{s.screen}'에 crop '{s.crop}'이 없습니다. crop 목록에 있는 것만 쓰세요")
    return reasons


def check_storyboard(sb: Storyboard, app: AppProfile, cfg: Config, pillar: str, brief: IdeaBrief,
                     voice_path: Path = Path("brand/voice.md")) -> tuple[float, list[str]]:
    reasons: list[str] = []
    scenes = sb.scenes
    if not scenes or scenes[0].template != "title":
        reasons.append("첫 장면은 title 템플릿이어야 합니다")
    else:
        first = scenes[0].title.strip()
        if first.startswith(app.name):
            reasons.append("첫 장면 제목이 앱 이름으로 시작합니다. 시청자의 상황으로 시작하세요")
        score, _ = score_hook(first)
        if score < cfg.hook_pass:
            reasons.append(f"첫 장면 제목의 훅 점수 {score:.0f}점이 기준 {cfg.hook_pass}점 미만입니다")
    if sb.caption.strip().startswith(app.name):
        reasons.append("캡션 첫 줄이 앱 이름으로 시작합니다")

    for i, s in enumerate(scenes, start=1):
        reasons += _limit_reasons(i, s, app)
        if s.spoken.strip() and speak_seconds(s.spoken, cfg.syllables_per_minute) > SCENE_MAX_SECONDS:
            secs = speak_seconds(s.spoken, cfg.syllables_per_minute)
            reasons.append(f"{i}번째 장면 대사가 {secs:.1f}초로 4초를 넘습니다. 줄이거나 장면을 나누세요")

    total = sum(scene_seconds(s, cfg.syllables_per_minute) for s in scenes)
    lo, hi = cfg.relate_seconds if pillar == "relate" else cfg.reel_seconds
    if not lo <= total <= hi:
        reasons.append(f"전체 {total:.1f}초가 {lo}~{hi}초 범위를 벗어납니다")

    if pillar == "news" and not any(s.template == "source" for s in scenes):
        reasons.append("뉴스는 출처 장면(source)이 있어야 합니다")
    if pillar != "relate":
        n = sum(s.in_carousel for s in scenes)
        lo_c, hi_c = cfg.carousel_slides
        if not lo_c <= n <= hi_c:
            reasons.append(f"카드뉴스 장수(in_carousel 장면)가 {n}장입니다. {lo_c}~{hi_c}장이어야 합니다")
    if len(sb.hashtags) != 3:
        reasons.append(f"해시태그가 {len(sb.hashtags)}개입니다. 정확히 3개여야 합니다")

    banned = list(dict.fromkeys(app.banned_phrases + load_common_banned(voice_path)))
    for where, text in _texts(sb):
        reasons += [f"{where}에 금지 표현 '{p}'이(가) 있습니다" for p in banned if p in text]
        reasons += [f"{where}에 AI 티가 나는 표현 '{p}'이(가) 있습니다" for p in find_slop(text)]
    return total, reasons
