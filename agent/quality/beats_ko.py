"""Beat-sheet checks: timing, caption length, loop."""
import re

from agent.models import Beat
from agent.quality.ko_text import eojeol_count, speak_seconds, syllables

_PUNCT = re.compile(r"[^\w가-힣]+$|^[^\w가-힣]+")


def _tokens(text: str) -> list[str]:
    return [t for t in (_PUNCT.sub("", w) for w in text.split()) if t]


def check_beats(
    beats: list[Beat], spm: int, min_s: float, max_s: float
) -> tuple[float, list[str]]:
    reasons: list[str] = []
    secs = [speak_seconds(b.spoken, spm) for b in beats]
    total = sum(secs)
    if secs and secs[0] > 3:
        reasons.append(f"훅이 {secs[0]:.1f}초로 3초를 넘습니다")
    for i, (b, s) in enumerate(zip(beats, secs), start=1):
        if i > 1 and s > 4:
            reasons.append(f"{i}번째 비트가 {s:.1f}초로 4초를 넘습니다")
        n = eojeol_count(b.on_screen)
        if n > 6:
            reasons.append(f"{i}번째 화면 자막이 {n}어절로 6어절을 넘습니다")
    if not (min_s <= total <= max_s):
        reasons.append(f"전체 {total:.1f}초가 {min_s:g}~{max_s:g}초 범위를 벗어납니다")
    if beats:
        last = beats[-1].spoken
        hook_words = [t for t in _tokens(beats[0].spoken) if syllables(t) >= 2]
        last_words = [t for t in _tokens(last) if syllables(t) >= 2]
        # either direction, so particles/endings on either side don't break the match
        if not any(t in last or any(w in t for w in last_words) for t in hook_words):
            reasons.append("마지막 비트가 훅의 단어를 반복하지 않습니다(루프 없음)")
    return total, reasons
