"""Quality gate: combines the Korean hook, beat and human-voice checks."""
from pathlib import Path

from agent.config import Config
from agent.models import AppProfile, Beat, GateResult, Hook, ReelDraft
from agent.quality.beats_ko import check_beats
from agent.quality.hook_ko import score_hook
from agent.quality.human_ko import find_slop, normalize_typography


def load_common_banned(voice_path: Path) -> list[str]:
    """Bullets under the '## 금지어' heading of brand/voice.md."""
    path = Path(voice_path)
    if not path.exists():
        return []
    words: list[str] = []
    in_section = False
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("#"):
            in_section = s.lstrip("#").strip() == "금지어"
            continue
        if in_section and s.startswith("- ") and s[2:].strip():
            words.append(s[2:].strip())
    return words


def normalize_draft(draft: ReelDraft) -> ReelDraft:
    """Typography-normalized copy of the draft; this is the text that ships."""
    n = normalize_typography
    return ReelDraft(
        hooks=[Hook(formula=h.formula, spoken=n(h.spoken), on_screen=n(h.on_screen)) for h in draft.hooks],
        chosen=draft.chosen,
        beats=[Beat(spoken=n(b.spoken), on_screen=n(b.on_screen)) for b in draft.beats],
        caption=n(draft.caption),
        hashtags=[n(t) for t in draft.hashtags],
    )


def run_gate(
    draft: ReelDraft, app: AppProfile, cfg: Config, voice_path: Path = Path("brand/voice.md")
) -> GateResult:
    d = normalize_draft(draft)
    reasons: list[str] = []

    if len(d.hooks) != 3:
        reasons.append(f"훅 후보가 {len(d.hooks)}개입니다. 정확히 3개여야 합니다")
    chosen_ok = 0 <= d.chosen < len(d.hooks)
    if not chosen_ok:
        reasons.append(f"선택한 훅 번호(chosen={d.chosen})가 훅 후보 범위를 벗어납니다")

    hook_score = 0.0
    if chosen_ok:
        hook_score, _ = score_hook(d.hooks[d.chosen].spoken)
        if hook_score < cfg.hook_pass:
            reasons.append(f"훅 점수 {hook_score:.0f}점이 기준 {cfg.hook_pass}점 미만입니다")
        if not d.beats or d.beats[0].spoken != d.hooks[d.chosen].spoken:
            reasons.append("첫 비트의 대사가 선택한 훅과 다릅니다. 첫 비트는 선택한 훅 문장 그대로여야 합니다")
        if d.beats and d.beats[0].on_screen != d.hooks[d.chosen].on_screen:
            reasons.append("첫 비트의 자막이 선택한 훅의 자막과 다릅니다. 첫 비트 자막은 선택한 훅 자막 그대로여야 합니다")

    total, beat_reasons = check_beats(
        d.beats, cfg.syllables_per_minute, cfg.min_seconds, cfg.max_seconds
    )
    reasons.extend(beat_reasons)

    if len(d.hashtags) != 3:
        reasons.append(f"해시태그가 {len(d.hashtags)}개입니다. 정확히 3개여야 합니다")

    texts: list[tuple[str, str]] = []
    for i, h in enumerate(d.hooks, start=1):
        texts += [(f"{i}번 훅 대사", h.spoken), (f"{i}번 훅 자막", h.on_screen)]
    for i, b in enumerate(d.beats, start=1):
        texts += [(f"{i}번째 비트 대사", b.spoken), (f"{i}번째 비트 자막", b.on_screen)]
    texts.append(("캡션", d.caption))
    texts += [(f"해시태그 {i}", t) for i, t in enumerate(d.hashtags, start=1)]

    banned = list(dict.fromkeys(app.banned_phrases + load_common_banned(voice_path)))
    for where, text in texts:
        for phrase in banned:
            if phrase in text:
                reasons.append(f"{where}에 금지 표현 '{phrase}'이(가) 있습니다")
        for phrase in find_slop(text):
            reasons.append(f"{where}에 AI 티가 나는 표현 '{phrase}'이(가) 있습니다")

    return GateResult(
        passed=not reasons, hook_score=hook_score, total_seconds=total, reasons=reasons
    )
