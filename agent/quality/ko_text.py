"""Korean syllable and speaking-time measurement (stdlib only)."""
import re

_TOKEN = re.compile(
    r"(?P<clock>\d+:\d+)"
    r"|(?P<num>\d+(?:,\d+)*)"
    r"|(?P<eng>[A-Za-z]+)"
    r"|(?P<hangul>[가-힣])"
)

_CLOCK_SYLLABLES = 3  # "여덟 시" style reading
_ENGLISH_WORD_SYLLABLES = 2


def _group_syllables(group: str, is_man_group: bool) -> int:
    """Syllables for one <=4-digit group (digits + place names)."""
    n = len(group)
    total = 0
    for i, ch in enumerate(group):
        if ch == "0":
            continue
        place = n - 1 - i  # 0 = ones, 1 = tens, 2 = hundreds, 3 = thousands
        if place == 0:
            total += 1  # digit name only
        elif ch == "1":
            total += 1  # place name only ("십", "백", "천")
        else:
            total += 2  # digit name + place name
    # A lone 1 before 만 is not spoken ("만", not "일만"); 일억, 일조 are spoken.
    if is_man_group and int(group) == 1:
        return 0
    return total


def _number_syllables(raw: str) -> int:
    digits = raw.replace(",", "").lstrip("0") or "0"
    if digits == "0":
        return 1  # 영
    groups = []
    while digits:
        groups.append(digits[-4:])
        digits = digits[:-4]
    total = 0
    for idx, group in enumerate(groups):
        if int(group) == 0:
            continue
        total += _group_syllables(group, idx == 1)
        if idx > 0:
            total += 1  # 만 / 억 / 조 ...
    return total


def syllables(text: str) -> int:
    total = 0
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind == "clock":
            total += _CLOCK_SYLLABLES
        elif kind == "num":
            total += _number_syllables(m.group())
        elif kind == "eng":
            total += _ENGLISH_WORD_SYLLABLES
        else:
            total += 1
    return total


def speak_seconds(text: str, spm: int = 330) -> float:
    return syllables(text) / spm * 60


def eojeol_count(text: str) -> int:
    return len(text.split())
