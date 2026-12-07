"""Typography normalisation and AI-slop detection for Korean copy."""
import json
import re
from pathlib import Path

_SLOP = json.loads((Path(__file__).parent / "slop_ko.json").read_text(encoding="utf-8"))
_INVISIBLE = re.compile("[​-‍﻿ ]")
_TABLE = str.maketrans({
    "–": "-", "…": "...",
    "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'",
})


def normalize_typography(text: str) -> str:
    text = re.sub(r"\s*—\s*", ", ", text)
    text = text.translate(_TABLE)
    return _INVISIBLE.sub("", text)


def find_slop(text: str) -> list[str]:
    return [p for p in _SLOP if p in text]
