"""Korean hook scoring (0-100)."""
import re

from agent.quality.human_ko import find_slop
from agent.quality.ko_text import syllables

WEIGHTS = {"LENGTH": 25, "SPECIFIC": 20, "ADDRESS": 20, "STAKES": 20, "CURIOSITY": 15}
STAKE_WORDS = [
    "깜빡", "날린", "놓친", "후회", "매번", "걱정", "몰라서", "손해", "지각", "잊",
    "잃", "낭비", "실수", "불안", "외로", "미룬", "늦",
]
_SPECIFIC = re.compile(r"\d")
_ADDRESS = re.compile(r"세요\?|나요\?|혹시|당신|하신 분")
_CURIOSITY = re.compile(r"\?|이유|방법|이것|딱 하나|아무도")


def score_hook(text: str) -> tuple[float, dict[str, float]]:
    n = syllables(text)
    if 8 <= n <= 22:
        length = 1.0
    else:
        dist = 8 - n if n < 8 else n - 22
        length = max(0.0, 1.0 - 0.1 * dist)
    parts = {
        "LENGTH": length,
        "SPECIFIC": 1.0 if _SPECIFIC.search(text) else 0.0,
        "ADDRESS": 1.0 if _ADDRESS.search(text) else 0.0,
        "STAKES": 1.0 if any(w in text for w in STAKE_WORDS) else 0.0,
        "CURIOSITY": 1.0 if _CURIOSITY.search(text) else 0.0,
    }
    total = sum(WEIGHTS[k] * v for k, v in parts.items())
    if find_slop(text):
        total = max(0.0, total - 20)
    return total, parts
