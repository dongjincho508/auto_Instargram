# 아이디어 엔진과 모션그래픽 렌더러 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 기획을 "네 기둥 + 후보 5개 심사"로 바꾸고, 영상을 HTML 템플릿 모션그래픽(릴스)과 카드뉴스 PNG로 만든다.

**Architecture:**
- 순서: 플래너가 칸마다 기둥(pillar)과 앱을 정한다 → `agent/ideas.py`가 후보를 만들고 심사해 `IdeaBrief`를 고른다(뉴스는 `agent/research.py`의 웹 검색 출처 필수) → `agent/storyboard.py`가 장면 목록(`Storyboard`)을 쓴다.
- `agent/render/`는 한 장의 HTML 페이지에 모든 장면과 Web Animations 타임라인을 올린다. Playwright로 프레임마다 시간을 지정해 JPEG을 찍고, ffmpeg에 파이프로 넘긴다. 같은 페이지를 카드뉴스 크기로 열어 장면별 PNG를 찍는다.
- `produce.py`가 이 단계들을 잇고, 기존 음성 합성과 음악 믹스를 재사용한다.

**Tech Stack:**
- 언어와 라이브러리: Python 3.13, pydantic, anthropic SDK(`beta.messages.parse`, web search 서버 도구), Playwright(사전 설치 Chromium), ffmpeg, Pillow, pytest
- 디자인: HTML/CSS, Pretendard 폰트

**Spec:** `docs/superpowers/specs/2026-12-09-idea-engine-motion-design.md`

## Global Constraints

- 기둥 id는 정확히 `news`, `list`, `dont`, `relate`다. 주간 기본 구성은 `[news, list, list, dont, relate]`이다.
- 심사 배점은 공유 30, 저장 25, 훅 25, 새로움 10, 앱 적합 10이다. 통과선은 70점이다. 칸마다 후보 5개를 만들고, 통과 후보가 없으면 1회 재생성한다.
- 기계 탈락 조건은 세 가지다: 제목이 앱 이름으로 시작함, 금지어(앱 `banned_phrases` + `brand/voice.md` 금지어), `news`(또는 `needs_source=true`)인데 출처가 0개.
- `news`에서 출처를 못 찾으면 그 칸은 `list`로 바뀐다. 요약 표 사유에 "뉴스 출처 없음 → list로 대체"를 적는다.
- 장면 템플릿 9종: `title`, `point`, `table`, `chat`, `stat`, `dont`, `screen`, `cta`, `source`
- 릴스 길이: `relate`는 5~12초, 나머지는 15~40초다. 카드뉴스는 5~10장이고, `relate`는 카드뉴스를 만들지 않는다.
- 첫 장면은 `title`이다. 첫 장면과 캡션 첫 줄은 앱 이름으로 시작하지 않는다.
- 릴스 1080×1920 30fps, 카드뉴스 1080×1350 PNG
  - 좌우 여백 96px, 8px 격자
  - 릴스 안전 영역: 위 180px, 아래 320px 비움
  - 바탕 미색 `#FAF7F2`, 글자 남색 `#1B2340`, 강조색은 앱 색(`brand_color`)
- 장면 전환은 0.25초, 줄 등장 간격은 0.08초다.
- 앱에 없는 기능, 의학적 효능, 출처 없는 제도·건강 수치는 말하지 않는다. 기존 한국어 품질 검사(금지어, AI 티 문구, 음절 수)는 대사와 화면 글자 모두에 적용한다.
- 실제 서비스(카카오톡 등) 화면을 모방하지 않는다. 대화창은 일반적인 말풍선이다.
- Claude 모델은 `cfg.model`(현재 `claude-opus-5-5`)을 쓴다.
  - 호출 패턴은 기존 `scriptwriter.draft_reel`과 같다: `betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`, `output_config={"effort": "medium"}`.
  - 웹 검색 도구 타입은 `web_search_20260318`이다.
- 커밋 메시지 끝에는 이 두 줄을 넣는다:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_012Yx1zXcKLnKL8FAN6ZK5oA`
  - 모델 id는 코드나 커밋에 적지 않는다(config 값 제외).
- 브랜치는 `claude/peaceful-ride-hhbm64`다. 비밀값과 영상은 커밋하지 않는다.

## Review Focus

1. **긴 한국어 문장:** 공백이 없는 긴 단어나 숫자·영문이 섞인 줄은 박스를 넘지 않아야 한다(`word-break: keep-all` + `overflow-wrap: anywhere`). 넘치면 넘침 검사가 잡아야 한다. 테스트는 Task 6.
2. **대사가 빈 장면:** `relate` 대화창처럼 말이 없는 장면은 `hold`초 동안 무음이 들어가고, 음성 합성이 실패하지 않아야 한다. 테스트는 Task 5.
3. **웹 검색 결과 형식:** 결과가 오류 객체(`{error_code: ...}`)이거나 `pause_turn`으로 끝나도 예외 없이 처리해야 한다. 앞의 경우는 출처 0개, 뒤의 경우는 이어서 요청한다. 테스트는 Task 3.
4. **이전 계획 재실행:** `runs/<week>/plan.json`이 옛 형식(`format` 필드만 있고 `pillar` 없음)이어도 로딩이 깨지지 않아야 한다. `pillar` 기본값은 `list`다. 테스트는 Task 2.
5. **crop이 없는 스크린샷:** `screen` 장면이 crop 없는 스크린샷을 가리키면 대본 재작성 사유로 처리해야 한다. 렌더러에서 터지면 안 된다. 테스트는 Task 4.

---

### Task 1: 데이터 모델과 설정

**Files:**
- Modify: `agent/models.py`, `agent/config.py`, `config.yaml`
- Test: `tests/test_models_ideas.py`, `tests/test_config.py`

**Interfaces:**
- Produces (in `agent/models.py`):
  - `PILLARS = ("news", "list", "dont", "relate")`
  - `class Crop(BaseModel)`: `name: str`, `x: int`, `y: int`, `w: int`, `h: int`
  - `Screen`에 `crops: list[Crop] = []` 추가
  - `AppProfile`에 `pillars: list[str] = list(PILLARS)` 추가. 검증: 모든 값이 `PILLARS`에 있어야 한다.
  - `PlanSlot`에 `pillar: str = "list"` 추가. `format`은 남기되 쓰지 않는다(옛 plan.json 호환).
  - `class Source(BaseModel)`: `url: str`, `title: str`, `quote: str`
  - `class IdeaCandidate(BaseModel)`:
    - `title: str`, `gist: str`, `share_to: str`, `save_reason: str`, `app_link: str`
    - `needs_source: bool`, `source_urls: list[str] = []`
    - `scores: dict[str, int]`(키는 `share`, `save`, `hook`, `fresh`, `app`), `notes: str = ""`
    - 프로퍼티 `total -> int`(scores 합)
  - `class IdeaBrief(BaseModel)`:
    - `pillar: str`, `idea: IdeaCandidate`, `sources: list[Source]`
    - `rejected: list[tuple[IdeaCandidate, str]]`(후보와 탈락 사유), `downgraded: bool = False`
  - `class Scene(BaseModel)`:
    - `template: Literal["title","point","table","chat","stat","dont","screen","cta","source"]`
    - `spoken: str = ""`, `hold: float | None = None`(대사가 없을 때 장면 길이)
    - `kicker: str = ""`, `title: str = ""`, `body: str = ""`, `number: str = ""`
    - `rows: list[list[str]] = []`(table)
    - `bubbles: list[Bubble] = []`(chat)
    - `bad: str = ""`, `good: str = ""`(dont)
    - `screen: str = ""`, `crop: str = ""`(screen: 스크린샷 파일명, crop 이름)
    - `in_carousel: bool = True`
  - `class Bubble(BaseModel)`: `side: Literal["left","right"]`, `text: str`, `name: str = ""`
  - `class Storyboard(BaseModel)`: `scenes: list[Scene]`, `caption: str`, `hashtags: list[str]`
- Produces (in `agent/config.py` `Config`):
  - `weekly_pillars: list[str] = ["news","list","list","dont","relate"]`
  - `idea_candidates: int = 5`, `idea_pass: int = 70`, `idea_retries: int = 1`
  - `relate_seconds: tuple[int,int] = (5,12)`, `reel_seconds: tuple[int,int] = (15,40)`
  - `carousel_slides: tuple[int,int] = (5,10)`
  - `research_max_uses: int = 5`
  - `slots_per_week`은 `len(weekly_pillars)`와 같아야 한다(검증).
  - `formats`, `max_scene_images`, `image_*`는 남겨 둔다(Imagen 코드 호환).

- [ ] **Step 1: Write the failing tests**

```python
def test_old_plan_slot_defaults_pillar():
    s = PlanSlot(week="2026-W50", index=0, day="mon", app_id="a", problem="p",
                 scenario_id="s", hook_formula_hint="h", format="demo")
    assert s.pillar == "list"

def test_app_rejects_unknown_pillar(app_dict):
    with pytest.raises(ValidationError):
        AppProfile(**{**app_dict, "pillars": ["memes"]})

def test_candidate_total():
    c = IdeaCandidate(title="t", gist="g", share_to="부모님", save_reason="r", app_link="l",
                      needs_source=False, scores={"share": 30, "save": 20, "hook": 25, "fresh": 5, "app": 10})
    assert c.total == 90

def test_config_slots_match_pillars():
    with pytest.raises(ValidationError):
        Config(slots_per_week=4, weekly_pillars=["news", "list", "list", "dont", "relate"])
```

`app_dict`는 `tests/fixtures/apps/`의 기존 앱 yaml을 읽는 fixture로 만든다.

- [ ] **Step 2: Run** `pytest tests/test_models_ideas.py tests/test_config.py -q`. Expected: FAIL(이름 없음).
- [ ] **Step 3: Implement** 위 Interfaces 그대로 구현한다. `config.yaml`에 `weekly_pillars`를 추가하고 `formats` 줄은 지운다.
- [ ] **Step 4: Run** `pytest -q tests/test_models_ideas.py tests/test_config.py tests/test_profiles.py`. Expected: PASS
- [ ] **Step 5: Commit** `feat: models for pillars, ideas and storyboards`

### Task 2: 플래너 기둥 회전

**Files:**
- Modify: `agent/planner.py`
- Test: `tests/test_planner.py`

**Interfaces:**
- Consumes: `Config.weekly_pillars`, `AppProfile.pillars`, `PlanSlot.pillar`
- Produces: `plan_week(...)`(시그니처 그대로)
  - 칸 i의 `pillar = cfg.weekly_pillars[i]`
  - 앱은 기존 LRU 규칙에, 그 기둥을 허용하는 앱만 후보로 거른다.
  - 허용 앱이 없으면 그 칸을 건너뛴다.
  - `format`은 `"demo"`로 고정한다.
  - `_pick_format`은 지운다.

- [ ] **Step 1: Write the failing tests**

```python
def test_pillars_follow_weekly_mix(apps, cfg):
    plan = plan_week(apps, cfg, "2026-W50", [])
    assert [s.pillar for s in plan] == ["news", "list", "list", "dont", "relate"]

def test_app_without_pillar_is_skipped_for_it(apps, cfg):
    for a in apps.values():
        a.pillars = ["list"]
    apps["drugalert"].pillars = ["list", "relate"]
    plan = plan_week(apps, cfg, "2026-W50", [])
    assert [s.app_id for s in plan if s.pillar == "relate"] == ["drugalert"]
    assert not any(s.pillar in ("news", "dont") for s in plan)

def test_history_from_old_plan_json_loads(tmp_path):
    # old plan.json rows have "format" and no "pillar"
    ...  # write one old row, call produce._history, assert pillar == "list"
```

기존 형식 회전 테스트는 지운다.

- [ ] **Step 2: Run** `pytest tests/test_planner.py -q`. Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `pytest tests/test_planner.py -q`. Expected: PASS
- [ ] **Step 5: Commit** `feat: planner rotates pillars instead of formats`

### Task 3: 뉴스 출처 조사

**Files:**
- Create: `agent/research.py`
- Test: `tests/test_research.py`

**Interfaces:**
- Produces: `find_sources(client, cfg: Config, topic: str, max_pages: int = 3) -> list[Source]`
  - `client.messages.create`를 호출한다. 인자:
    - `tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": cfg.research_max_uses, "user_location": {"type": "approximate", "country": "KR"}}]`
    - system에 "한국 공공기관(go.kr), 언론사, 공식 발표만 근거로 쓰라"를 넣는다.
  - 응답 처리:
    - `stop_reason == "pause_turn"`이면 assistant content를 붙여 다시 요청한다. 최대 `max_pages`번까지다.
    - `web_search_tool_result` 블록의 `content`가 list면 각 항목의 `url`과 `title`을 모은다. 객체(오류)면 건너뛴다.
    - 텍스트 블록의 `citations`에서 `url`과 `cited_text`를 모아 `quote`로 쓴다.
    - 인용(quote)이 있는 출처만 반환한다. URL 기준으로 중복을 없애고, `.go.kr`이 먼저 오게 정렬한다.
  - `refusal`이면 빈 리스트를 반환한다.

- [ ] **Step 1: Write the failing tests** (가짜 client가 `SimpleNamespace` 응답을 순서대로 돌려준다)

```python
def test_collects_cited_sources_and_sorts_gov_first(): ...
    # result list has news.example and www.mohw.go.kr; text block cites both
    # -> [mohw.go.kr, news.example], each with quote == cited_text
def test_error_result_gives_no_sources(): ...      # content={"type":"web_search_tool_result_error","error_code":"max_uses_exceeded"}
def test_pause_turn_continues_once(): ...         # first stop_reason pause_turn, second end_turn -> 2 calls, sources from 2nd
def test_uncited_results_are_dropped(): ...
def test_refusal_returns_empty(): ...
```

- [ ] **Step 2: Run** `pytest tests/test_research.py -q`. Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `pytest tests/test_research.py -q`. Expected: PASS
- [ ] **Step 5: Commit** `feat: web-search sources for news ideas`

### Task 4: 아이디어 엔진

**Files:**
- Create: `agent/ideas.py`, `brand/research/swipe-2026-12.md`(`~/.claude/instagram/swipe.md`의 "손으로 읽은 결과" 절을 그대로 복사)
- Test: `tests/test_ideas.py`

**Interfaces:**
- Consumes: `find_sources`(Task 3), `load_common_banned`(`agent/quality/gate.py`), 모델(Task 1)
- Produces:
  - `PILLAR_GUIDE: dict[str, str]`: 기둥별 설명과 좋은 예·나쁜 예 2개씩. 예시는 스펙의 "우리 버전" 표에서 가져온다.
  - `class IdeaSet(BaseModel)`: `candidates: list[IdeaCandidate]`. 구조화 출력 스키마로 쓴다.
  - `machine_reasons(c: IdeaCandidate, app: AppProfile, pillar: str, sources: list[Source]) -> list[str]`
    - 앱 이름 시작, 금지어, 출처 없음을 검사한다.
    - 출처 검사는 `pillar == "news" or c.needs_source`이고 `c.source_urls` 중 `sources`의 url과 일치하는 것이 0개면 탈락이다.
  - `recent_titles(runs: Path, week: str, weeks: int = 4) -> list[str]`: 지난 주들의 `*/idea.json`에서 선택된 제목을 읽는다.
  - `pick_idea(client, cfg: Config, app: AppProfile, slot: PlanSlot, recent: list[str]) -> IdeaBrief | None`
    1. `news`면 `find_sources(client, cfg, f"{app.audience} 관련 최근 생활 제도·일정 변화")`를 부른다. 0개면 `pillar="list"`, `downgraded=True`로 진행한다.
    2. `client.beta.messages.parse(..., output_format=IdeaSet)`로 후보 `cfg.idea_candidates`개를 만든다.
       - 사용자 메시지에 넣는 것: 앱 yaml, 기둥 가이드, swipe 요약 파일, `recent`, 출처 목록(번호, url, quote)
       - 후보마다 scores를 스스로 매기되, 훅이 앱 이름으로 시작하면 hook 0점이고, `relate`는 app 10점이라는 규칙을 프롬프트에 넣는다.
    3. 기계 검사를 통과하고 `total >= cfg.idea_pass`인 후보 중 최고점을 고른다. 없으면 탈락 사유를 넣어 `cfg.idea_retries`회 재생성한다. 그래도 없으면 `None`을 반환한다.
    4. 반환하는 `IdeaBrief.sources`는 선택 후보의 `source_urls`와 일치하는 `Source`만 담는다.
- `screen` crop 규칙 검사는 Task 5의 storyboard 검사가 맡는다.

- [ ] **Step 1: Write the failing tests** (가짜 client, `find_sources`는 monkeypatch)

```python
def test_rejects_title_starting_with_app_name(app): ...
def test_news_without_matching_source_rejected(app): ...
def test_news_with_no_sources_downgrades_to_list(app, monkeypatch): ...   # brief.pillar == "list", downgraded
def test_picks_highest_passing_candidate(app): ...                         # 60, 85(app-name title), 75 -> picks 75
def test_retries_once_then_none(app): ...                                  # all < 70 twice -> None, 2 parse calls
def test_recent_titles_reads_previous_weeks(tmp_path): ...
```

- [ ] **Step 2: Run** `pytest tests/test_ideas.py -q`. Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `pytest tests/test_ideas.py -q`. Expected: PASS
- [ ] **Step 5: Commit** `feat: idea engine with pillar candidates and scoring`

### Task 5: 스토리보드 작성과 검사, 무음 장면

**Files:**
- Create: `agent/storyboard.py`, `agent/quality/storyboard_gate.py`
- Modify: `agent/voice.py` (`synthesize_beats`가 빈 대사를 무음으로 처리)
- Delete: `agent/scriptwriter.py`의 `FORMAT_GUIDE`, `ReelDraft` 흐름 → 스토리보드로 교체한다.
  - `KOREAN_GUIDANCE` 중 숫자 규칙과 훅 점수 설명은 `storyboard.py`로 옮긴다.
  - `scriptwriter.py`는 지우고, `tests/test_scriptwriter.py`도 지운다. `ReelDraft`, `Beat`, `Card`, `Hook`도 `models.py`에서 지운다.
  - `gate.py`는 `load_common_banned`만 남긴다.
- Test: `tests/test_storyboard.py`, `tests/quality/test_storyboard_gate.py`, `tests/test_voice.py`

**Interfaces:**
- Produces:
  - `LIMITS: dict[str, dict[str, int]]`: 템플릿별 글자 수 한도
    - `title`: kicker 12, title 24
    - `point`: title 30, body 40
    - `stat`: number 8, title 24
    - `dont`: bad 30, good 30
    - `table`: 칸 12자, 최대 6행 3열
    - `chat`: 말풍선 24자, 2~6개
    - `screen`: title 24
    - `cta`: title 16, body 24
    - `source`: body 60
  - `check_storyboard(sb: Storyboard, app: AppProfile, cfg: Config, pillar: str, brief: IdeaBrief) -> tuple[float, list[str]]`
    - (총 예상 초, 사유 목록)을 반환한다. 사유가 비어 있으면 통과다.
    - 검사 항목:
      - 첫 장면은 `title`이고 앱 이름으로 시작하지 않는다.
      - 훅 점수(`score_hook(scenes[0].title)`) ≥ `cfg.hook_pass`
      - 글자 수 한도(LIMITS)
      - 길이: 대사 장면은 `speak_seconds`, 무음 장면은 `hold`(기본 1.5)를 더해 기둥별 범위 안
      - 대사 한 장면은 4초 이하
      - `screen` 장면은 앱 스크린샷 중 해당 파일·crop이 실제로 있다
      - `news`면 `source` 장면이 있다
      - 카드뉴스 장수(`in_carousel` 장면 수)는 5~10. `relate`는 검사하지 않는다.
      - 해시태그 정확히 3개
      - 모든 글자에 금지어·AI 티 검사(`find_slop`)
      - 캡션 첫 줄이 앱 이름으로 시작하지 않는다
  - `write_storyboard(client, cfg, app, slot, brief) -> tuple[Storyboard | None, list[str], int]`
    - (스토리보드, 마지막 사유, 시도 수)를 반환한다.
    - `beta.messages.parse(output_format=Storyboard)`를 쓰고, 실패 사유와 이전 초안을 넣어 `cfg.max_attempts`회까지 다시 쓴다.
    - 각 텍스트에 `normalize_typography`를 적용한다.
    - 시스템 프롬프트 = 기존 스킬 파일들 + `brand/voice.md` + 스토리보드 규칙(템플릿 설명, LIMITS, 기둥별 구성 가이드, 출처 장면 규칙, 앱 스크린샷 crop 목록)
  - `synthesize_beats(engine, beats, out_dir, gap=0.15)`
    - `beats`는 `.spoken`과 `.hold`를 가진 객체 목록이다.
    - `spoken`이 비어 있으면 `hold or 1.5`초 무음을 쓰고 TTS를 부르지 않는다.

- [ ] **Step 1: Write the failing tests**

```python
def test_first_scene_must_be_title_not_app_name(app, cfg, brief): ...
def test_point_title_over_30_chars_fails(app, cfg, brief): ...
def test_relate_length_window(app, cfg, brief): ...           # 14s relate fails, 8s passes
def test_screen_scene_needs_existing_crop(app, cfg, brief): ...  # crop "missing" -> reason contains "crop"
def test_news_needs_source_scene(app, cfg, brief): ...
def test_carousel_count_bounds_skip_relate(app, cfg, brief): ...
def test_silent_scene_writes_hold_seconds(tmp_path):
    voice, starts = synthesize_beats(FakeTTS(), [Scene(template="chat", hold=2.0), Scene(template="title", title="t", spoken="가나다")], tmp_path)
    assert starts[1] == pytest.approx(2.15, abs=0.01)
def test_write_storyboard_retries_with_reasons(app, cfg, brief): ...  # first bad, second good -> attempts 2, 2nd message has the reason
```

- [ ] **Step 2: Run** `pytest tests/test_storyboard.py tests/quality/test_storyboard_gate.py tests/test_voice.py -q`. Expected: FAIL
- [ ] **Step 3: Implement.** 옛 모듈과 테스트(`scriptwriter`, `gate` 일부, `beats_ko`가 `Beat`에 묶여 있으면 해당 부분)를 함께 정리한다.
- [ ] **Step 4: Run** `pytest -q --ignore=tests/test_produce.py --ignore=tests/record`. Expected: PASS(produce와 record는 Task 8에서 정리)
- [ ] **Step 5: Commit** `feat: storyboard writer and checks replace beat scripts`

### Task 6: HTML 템플릿과 렌더러

**Files:**
- Create:
  - `agent/render/__init__.py`, `agent/render/page.py`, `agent/render/motion.py`
  - `agent/render/templates/page.html`, `agent/render/templates/style.css`, `agent/render/templates/timeline.js`
- Add fonts: `assets/fonts/Pretendard-Regular.otf`, `assets/fonts/Pretendard-ExtraBold.otf`
  - Pretendard v1.3.9 릴리스(OFL, 기존 LICENSE.txt와 같은 라이선스)에서 받는다.
- Test: `tests/render/test_page.py`, `tests/render/test_motion.py`

**Interfaces:**
- Consumes: `Storyboard`, `Scene`(Task 1), `brand_color`(`agent/record/cards.py` → 이 Task에서 `agent/render/page.py`로 옮긴다)
- Produces:
  - `build_page(sb: Storyboard, app: AppProfile, starts: list[float], total: float, mode: Literal["reel","carousel"], asset_dir: Path) -> str`
    - 완성된 HTML 문자열을 반환한다.
    - 장면마다 `<section class="scene t-{template}" data-i="{i}" data-start=.. data-end=..>`를 만든다.
    - 텍스트 블록에는 `data-fit` 속성을 단다.
    - `screen` 장면은 crop 영역을 잘라 `asset_dir`에 PNG로 저장하고 `<img>`로 넣는다(가로 900px 이상으로 확대).
    - CSS 변수 `--brand`에 앱 색을 넣는다.
    - `mode="carousel"`이면 `body.carousel`(1080×1350), `relate`면 쓰지 않는다.
  - `timeline.js`: `window.buildTimeline()`이 장면별 등장(줄 단위 0.08초 간격 떠오름), 전환(0.25초 슬라이드+페이드), chat 말풍선 순차 등장 애니메이션을 `element.animate`로 만들고 모두 pause한다.
    - `window.seek(ms)`는 모든 애니메이션의 `currentTime`을 지정한다.
    - `window.overflow()`는 `[{scene, field}]`를 반환한다. 대상은 `data-fit` 요소 중 `scrollHeight > clientHeight + 1` 또는 `scrollWidth > clientWidth + 1`인 것이다.
  - `class Overflow(Exception)`: `.items: list[dict]`
  - `render_reel(sb, app, starts, total, out: Path, fps: int = 30) -> Path`
    - Playwright chromium, viewport 1080×1920, deviceScaleFactor 1
    - `overflow()`가 비어 있지 않으면 `Overflow`를 던진다.
    - 프레임 k마다 `seek(k/fps*1000)` 후 `page.screenshot(type="jpeg", quality=92)`를 찍는다.
    - 찍은 바이트는 `ffmpeg -f image2pipe -framerate {fps} -i - -c:v libx264 -pix_fmt yuv420p -crf 18` stdin으로 바로 넘긴다.
    - 직전 프레임과 바이트가 같으면 재사용한다(성능).
  - `render_carousel(sb, app, out_dir: Path) -> list[Path]`
    - 1080×1350으로 연다. `in_carousel` 장면마다 그 장면만 보이게 하고, 애니메이션 끝 상태에서 `out_dir/NN.png`를 찍는다.
    - 넘침이 있으면 `Overflow`를 던진다.
- 디자인: Global Constraints의 값을 쓴다.
  - 글자: `word-break: keep-all; overflow-wrap: anywhere; line-height: 1.32`
  - 크기:
    - 제목: 릴스 88px, 카드 76px
    - 본문: 릴스 52px, 카드 46px
    - 말 자막 영역: 아래 안전 영역 바로 위, 40px
  - 말 자막 영역은 장면 `spoken`이 그 장면의 화면 글자와 다를 때만 채운다.

- [ ] **Step 1: Write the failing tests**

```python
def test_page_has_one_section_per_scene(sb, app, tmp_path): ...
def test_reel_renders_expected_duration(sb, app, tmp_path):
    out = render_reel(sb, app, starts=[0, 1.0, 2.0], total=3.0, out=tmp_path / "r.mp4")
    info = probe(out); assert (info["width"], info["height"]) == (1080, 1920); assert abs(info["duration"] - 3.0) < 0.1
def test_long_unbroken_korean_word_is_caught(sb_long, app, tmp_path):
    with pytest.raises(Overflow) as e: render_reel(...)
    assert e.value.items[0]["field"] == "title"
def test_carousel_writes_one_png_per_slide(sb, app, tmp_path): ...   # sizes 1080x1350, count == in_carousel scenes
def test_screen_scene_uses_crop(sb_screen, app, tmp_path): ...       # cropped asset width >= 900
```

- [ ] **Step 2: Run** `pytest tests/render -q`. Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `pytest tests/render -q`. Expected: PASS
- [ ] **Step 5: 눈으로 확인.** 샘플 스토리보드(`tests/fixtures/storyboards/drugalert-list.json`, 이 Task에서 작성)로 아래를 만들어 스크린샷을 확인한다.
  - 릴스 프레임 6장 스트립
  - 카드뉴스 전체
  - 글자 정렬·여백·안전 영역을 보고 고친다.
  - 결과 이미지는 커밋하지 않고, 컨트롤러가 대표에게 보낸다.
- [ ] **Step 6: Commit** `feat: HTML motion-graphics renderer for reels and carousels`

### Task 7: 스크린샷 crop 값

**Files:**
- Modify: `apps/*.yaml`(각 `screens` 항목에 `crops`), `tests/test_profiles.py`
- Test: `tests/test_profiles.py`

**Interfaces:**
- Consumes: `Crop`(Task 1)
- Produces: 앱마다 crop 최소 2개
  - 이름은 화면 내용을 뜻하는 짧은 영어다. 예: `alarm-card`, `meds-list`.
  - crop은 스토어 이미지 위쪽 마케팅 제목 띠를 포함하지 않는 앱 UI 영역이다.

- [ ] **Step 1: Write the failing test**

```python
def test_each_app_has_two_crops_inside_image():
    for app in load_apps(Path("apps")).values():
        crops = [(s, c) for sc in app.scenarios for s in sc.screens for c in s.crops]
        assert len(crops) >= 2, app.id
        for s, c in crops:
            w, h = Image.open(Path(sc.file) / s.file).size
            assert 0 <= c.x and 0 <= c.y and c.x + c.w <= w and c.y + c.h <= h
```

- [ ] **Step 2: Run** `pytest tests/test_profiles.py -q`. Expected: FAIL
- [ ] **Step 3: 이미지를 열어 보고 crop 값을 정해 yaml에 넣는다.** 앱 7개 모두 넣는다.
- [ ] **Step 4: Run** `pytest tests/test_profiles.py -q`. Expected: PASS
- [ ] **Step 5: Commit** `feat: app UI crops for screen scenes`

### Task 8: produce 연결, 옛 렌더 경로 정리, 캡션 검사

**Files:**
- Modify:
  - `agent/produce.py`
  - `agent/compose.py`(ASS 제거, `mux_reel` 추가)
  - `.github/workflows/produce.yml`(artifact 경로)
  - `README.md`(형식 설명을 기둥 설명으로)
- Delete: `agent/record/screens.py`, `agent/record/cards.py`, `tests/record/test_screens.py`, `tests/record/test_cards.py`
- Test: `tests/test_produce.py`(다시 쓴다), `tests/test_compose.py`

**Interfaces:**
- Consumes: `pick_idea`, `recent_titles`(Task 4), `write_storyboard`(Task 5), `synthesize_beats`(Task 5), `render_reel`, `render_carousel`, `Overflow`(Task 6)
- Produces:
  - `compose.mux_reel(video: Path, voice: Path, music: Path, out: Path) -> Path`
    - 지금의 `compose_reel`에서 자막 필터만 뺀 것이다. 음성 0dB, 음악 -20dB, 끝 1초 페이드.
  - `_make_slot` 단계(각 단계 실패는 기존 `StageError` 형식):
    - 아이디어 → `idea.json`
    - 대본 → `storyboard.json`
    - 음성 합성
    - 렌더
      - `Overflow`면 넘친 장면·필드를 사유로 넣어 `write_storyboard`를 1회 다시 부르고 재렌더한다.
      - 그래도 넘치면 실패로 처리한다.
    - 합성 → `final.mp4`, `cover.jpg`
    - 카드뉴스 → `carousel/NN.png`(`relate` 제외)
    - 캡션 → `caption.txt`
      - `캡션 첫 줄\n\n본문\n\n#a #b #c`로 쓴다.
      - `python3 .claude/skills/ig-caption/caption.py caption.txt --json`을 돌려 FAIL이 있으면 사유에 적는다. 슬롯 실패로 만들지는 않는다.
  - `SlotResult`에 `pillar`, `idea_title`, `idea_score`, `sources`, `slides`를 추가한다.
  - 요약 표 열: 슬롯 | 기둥 | 앱 | 아이디어 제목 | 심사 점수 | 출처 수 | 릴스 길이 | 카드 장수 | 상태 | 사유·참고
    - 다운그레이드된 칸은 사유에 "뉴스 출처 없음 → list로 대체"를 적는다.
  - `Deps`에서 `images`를 뺀다. `screens` 종류는 새 경로를 쓰고, 라이브 녹화(web/android/mockup) 경로는 지금처럼 남긴다.
  - workflow artifact에 `runs/**/carousel/*.png`, `runs/**/caption.txt`, `runs/**/idea.json`을 추가한다.
- 테스트용 가짜:
  - Claude client는 아이디어 응답과 스토리보드 응답을 순서대로 돌려준다.
  - `FakeTTS`를 쓴다.
  - 렌더는 실제 Playwright로 짧은 스토리보드(3장면, 6초)를 돌린다.

- [ ] **Step 1: Write the failing tests**

```python
def test_slot_produces_reel_carousel_caption(tmp_path, ...): ...      # final.mp4, carousel/01.png.., caption.txt, idea.json
def test_relate_slot_has_no_carousel(...): ...
def test_overflow_triggers_one_rewrite(...): ...                       # 2 storyboard calls; 2nd message mentions the overflowing field
def test_idea_none_fails_slot_with_reason(...): ...                    # status failed, reason starts "아이디어 실패"
def test_summary_columns(...): ...                                     # header row exactly as specified; downgraded note present
def test_mux_reel_has_audio_and_video(tmp_path): ...
```

- [ ] **Step 2: Run** `pytest tests/test_produce.py tests/test_compose.py -q`. Expected: FAIL
- [ ] **Step 3: Implement.** 옛 모듈을 지우고, import가 남지 않게 `grep -rn "screens_video\|card_frame\|build_ass\|ReelDraft" agent tests`가 빈 결과인지 확인한다.
- [ ] **Step 4: Run** `pytest -q`. Expected: 전부 PASS
- [ ] **Step 5: Commit** `feat: produce runs ideas, storyboard, motion reel and carousel`

### Task 9: 실제 API 한 칸 시험(컨트롤러가 직접)

**Files:** 없음(결과물은 커밋하지 않음)

- [ ] **Step 1:** `ANTHROPIC_API_KEY`가 이 세션에 없으면 건너뛰고 대표에게 Actions 실행을 안내한다.
  - 있으면 `python -m agent.produce --week 2026-W51 --only drugalert`로 한 칸을 돌린다.
- [ ] **Step 2:** 결과 `summary.md`, 프레임 스트립, 카드뉴스를 대표에게 보낸다.
