from typing import Literal

from pydantic import BaseModel, model_validator


class ApkSource(BaseModel):
    repo: str
    tag: str
    asset: str


class Screen(BaseModel):
    """One store screenshot (file name inside the scenario folder) and what it shows."""
    file: str
    shows: str


class Scenario(BaseModel):
    id: str
    kind: Literal["web", "android", "mockup", "screens"]
    file: str
    shows: str
    apk: ApkSource | None = None
    fixtures: list[str] = []
    screens: list[Screen] = []

    @model_validator(mode="after")
    def _check_kind(self):
        if self.kind == "android" and self.apk is None:
            raise ValueError("kind 'android' requires apk")
        if self.kind == "screens" and not self.screens:
            raise ValueError("kind 'screens' requires screens")
        return self


class AppProfile(BaseModel):
    id: str
    name: str
    package: str
    audience: str
    problems: list[str]
    features: list[str]
    banned_phrases: list[str]
    tone: str
    music_mood: Literal["calm", "bright", "warm"]
    link: str
    weight: float = 1.0
    max_per_two_weeks: int | None = None
    scenarios: list[Scenario]


FORMATS = ("demo", "scene", "compare", "checklist", "quiz")


class PlanSlot(BaseModel):
    week: str
    index: int
    day: str
    app_id: str
    problem: str
    scenario_id: str
    hook_formula_hint: str
    # Reel format, rotated by the planner: demo / scene / compare / checklist / quiz
    format: str = "demo"


class Hook(BaseModel):
    formula: str
    spoken: str
    on_screen: str


class Card(BaseModel):
    """A designed text card drawn in the app's brand color.

    statement: title only. list: title + up to 4 items. compare: title + [before, after].
    quiz: title (the question) + [option A, option B].
    """
    style: Literal["statement", "list", "compare", "quiz"]
    title: str
    items: list[str] = []


class Beat(BaseModel):
    spoken: str
    on_screen: str
    # What is shown under this beat (screens scenarios only); first match wins: scene, card, screen.
    screen: int | None = None
    card: Card | None = None
    # English prompt for an AI-generated situation photo (no text, no visible faces).
    scene: str | None = None


class ReelDraft(BaseModel):
    hooks: list[Hook]
    chosen: int
    beats: list[Beat]
    caption: str
    hashtags: list[str]


class GateResult(BaseModel):
    passed: bool
    hook_score: float
    total_seconds: float
    reasons: list[str]
    # The last draft that failed, kept so a failed slot can be diagnosed.
    last_draft: ReelDraft | None = None


class SlotResult(BaseModel):
    slot: PlanSlot
    status: Literal["done", "failed", "skipped"]
    reason: str = ""
    attempts: int = 0
    seconds: float | None = None
    hook_seconds: float | None = None
