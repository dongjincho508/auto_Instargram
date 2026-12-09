from typing import Literal

from pydantic import BaseModel, model_validator


class ApkSource(BaseModel):
    repo: str
    tag: str
    asset: str


PILLARS = ("news", "list", "dont", "relate")


class Crop(BaseModel):
    """A region of a store screenshot that shows app UI only (no marketing headline)."""
    name: str
    x: int
    y: int
    w: int
    h: int


class Screen(BaseModel):
    """One store screenshot (file name inside the scenario folder) and what it shows."""
    file: str
    shows: str
    crops: list[Crop] = []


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
    # Content pillars this app may appear in (see PILLARS).
    pillars: list[str] = list(PILLARS)

    @model_validator(mode="after")
    def _check_pillars(self):
        bad = [p for p in self.pillars if p not in PILLARS]
        if bad:
            raise ValueError(f"unknown pillars: {bad}")
        return self


FORMATS = ("demo", "scene", "compare", "checklist", "quiz")


class PlanSlot(BaseModel):
    week: str
    index: int
    day: str
    app_id: str
    problem: str
    scenario_id: str
    hook_formula_hint: str
    # Legacy reel format; kept so old plan.json files still load.
    format: str = "demo"
    pillar: str = "list"


class Source(BaseModel):
    url: str
    title: str
    quote: str


class Scores(BaseModel):
    """Judge scores: share 30, save 25, hook 25, fresh 10, app fit 10."""
    share: int = 0
    save: int = 0
    hook: int = 0
    fresh: int = 0
    app: int = 0


class IdeaCandidate(BaseModel):
    title: str
    gist: str
    share_to: str
    save_reason: str
    app_link: str
    needs_source: bool
    source_urls: list[str] = []
    scores: Scores
    notes: str = ""

    @property
    def total(self) -> int:
        return sum(self.scores.model_dump().values())


class IdeaBrief(BaseModel):
    pillar: str
    idea: IdeaCandidate
    sources: list[Source] = []
    rejected: list[tuple[IdeaCandidate, str]] = []
    downgraded: bool = False


class Bubble(BaseModel):
    side: Literal["left", "right"]
    text: str
    name: str = ""


class Scene(BaseModel):
    template: Literal["title", "point", "table", "chat", "stat", "dont", "screen", "cta", "source"]
    spoken: str = ""
    # Seconds on screen when there is nothing to say.
    hold: float | None = None
    kicker: str = ""
    title: str = ""
    body: str = ""
    number: str = ""
    rows: list[list[str]] = []
    bubbles: list[Bubble] = []
    bad: str = ""
    good: str = ""
    screen: str = ""
    crop: str = ""
    in_carousel: bool = True


class Storyboard(BaseModel):
    scenes: list[Scene]
    caption: str
    hashtags: list[str]


class SlotResult(BaseModel):
    slot: PlanSlot
    status: Literal["done", "failed", "skipped"]
    reason: str = ""
    attempts: int = 0
    seconds: float | None = None
    hook_seconds: float | None = None
    pillar: str = ""
    idea_title: str = ""
    idea_score: int | None = None
    sources: int = 0
    slides: int = 0
