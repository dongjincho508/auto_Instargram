"""Shared banned-word list (brand/voice.md); the storyboard checks live in storyboard_gate.py."""
from pathlib import Path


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
