from pathlib import Path

import yaml
from pydantic import BaseModel, model_validator

from agent.models import AppProfile


class Config(BaseModel):
    slots_per_week: int = 5
    days: list[str] = ["mon", "tue", "wed", "thu", "fri"]
    syllables_per_minute: int = 330
    target_seconds: int = 30
    min_seconds: int = 15
    max_seconds: int = 45
    hook_pass: int = 50
    max_attempts: int = 3
    tts_voice: str = "ko-KR-Neural2-A"
    tts_speaking_rate: float = 0.95
    model: str = "claude-opus-5-5"
    skills_dir: str = ".claude/skills"
    runs_dir: str = "runs"
    # Legacy reel formats (unused by the pillar planner).
    formats: list[str] = ["demo", "scene", "compare", "checklist", "quiz"]
    # AI situation images (Vertex AI Imagen, same Google Cloud service account as TTS).
    image_model: str = "imagen-4.0-fast-generate-001"
    image_location: str = "us-central1"
    max_scene_images: int = 3
    # Pillar of each weekly slot, in order (agent/models.py PILLARS).
    weekly_pillars: list[str] = ["news", "list", "list", "dont", "relate"]
    idea_candidates: int = 5
    idea_pass: int = 70
    idea_retries: int = 1
    relate_seconds: tuple[int, int] = (5, 12)
    reel_seconds: tuple[int, int] = (15, 40)
    carousel_slides: tuple[int, int] = (5, 10)
    research_max_uses: int = 5

    @model_validator(mode="after")
    def _check_mix(self):
        from agent.models import PILLARS

        if self.slots_per_week != len(self.weekly_pillars):
            raise ValueError("slots_per_week must equal len(weekly_pillars)")
        bad = [p for p in self.weekly_pillars if p not in PILLARS]
        if bad:
            raise ValueError(f"unknown pillars: {bad}")
        return self


def load_config(path: Path) -> Config:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Config(**data)


def load_apps(dir: Path) -> dict[str, AppProfile]:
    apps: dict[str, AppProfile] = {}
    for f in sorted(Path(dir).glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        app = AppProfile(**data)
        if app.id != f.stem:
            raise ValueError(f"app id '{app.id}' does not match file name '{f.name}'")
        apps[app.id] = app
    return apps
