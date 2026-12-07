# 인스타그램 앱 마케팅 에이전트 1단계 (제작 dry-run) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주간 계획부터 대본 작성, 한국어 품질 검사, 앱 화면 녹화, TTS, 영상 합성까지 GitHub Actions에서 실행해, 게시하지 않은 9:16 릴스 영상을 미리보기 아티팩트로 만든다.

**Architecture:** 이 저장소에 Python 패키지 `agent/`를 두고, 단계마다 모듈을 하나씩 만든다. 각 모듈은 파일을 입력받아 파일을 내놓는다(`runs/<주차>/<슬롯>/`). 외부 서비스(Claude API, Google TTS, 에뮬레이터, 브라우저)는 얇은 어댑터 뒤에 두고, 테스트에서는 가짜 구현을 쓴다. 워크플로 하나(`produce.yml`)가 에뮬레이터를 띄운 상태에서 `python -m agent.produce`를 실행한다.

**Tech Stack:** Python 3.12, pydantic 2, PyYAML, anthropic SDK(`claude-opus-5-5`), google-cloud-texttospeech, Playwright(Python), Maestro CLI, adb, ffmpeg/ffprobe, pytest, GitHub Actions(`reactivecircus/android-emulator-runner@v2`).

**Spec:** `docs/superpowers/specs/2026-12-07-ig-app-marketing-agent-design.md`

**범위:** 설계 7절의 0단계 중 코드로 할 수 있는 부분(앱 프로필, 말투, 설정)과 1단계(제작 dry-run). 영상 저장소 업로드, 승인 이슈, 인스타그램 게시, 토큰 갱신, 인사이트, 주간 분석은 **2단계 계획**에서 다룬다. 1단계 미리보기는 GitHub Actions 아티팩트로 본다.

## Global Constraints

- 영상: MP4, H.264 + AAC, 1080x1920, 30fps, 길이 15~45초.
- 자막 안전 영역: y=230~1440, 오른쪽 230px는 비운다. 화면 카드 하나당 6어절 이하. 훅 카드는 0초부터 보인다.
- 훅: 3초 이내, 한국어 훅 점수 50점 이상이면 통과(목표 70점).
- 대본 재작성은 슬롯당 최대 3회. 3회 모두 실패하면 그 슬롯은 건너뛰고 사유를 기록한다.
- 화자: 차분한 30대 존댓말, 여성 TTS(`ko-KR-Neural2-A`, 설정으로 변경 가능).
- 주 5슬롯(월~금). Point-Clock은 2주에 최대 1슬롯. 같은 앱을 연속 슬롯에 두지 않는다.
- 다시온은 실제 앱 화면을 녹화하지 않는다. `assets/mockups/dasion/`의 이미지로만 영상을 만든다.
- 금지 표현은 `apps/<앱>.yaml`의 `banned_phrases`로 검사한다. 약알림: "치료", "효과 보장", "완치". 다시온: 외모·조건 비교 표현, 재혼·사별 낙인 표현.
- 영상 파일(`*.mp4`, `*.wav`)은 커밋하지 않는다(`.gitignore`).
- 원본 스킬 파일 `.claude/skills/ig-*`는 수정하지 않는다. 읽기만 한다.
- Claude 호출: `claude-opus-5-5`, `output_config={"effort": "medium"}`, 시스템 프롬프트 캐시(top-level `cache_control={"type": "ephemeral"}`), 거절 대비 서버 측 fallback(`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`), 응답은 pydantic 구조화 출력(`client.beta.messages.parse(..., output_format=ReelDraft)`).
- 시크릿: `ANTHROPIC_API_KEY`, `GCP_TTS_CREDENTIALS_JSON`(서비스 계정 JSON), `APP_REPOS_TOKEN`(앱 저장소 읽기 전용).

## Review Focus

1. **한국어 문장 부호와 숫자 혼합** ("4만 원", "8:00", "3회", 영어 앱 이름 "Point-Clock"): 음절 수와 말하기 시간이 숫자를 읽는 소리 길이로 계산돼야 한다. "4만 원"이 3음절로 세어지면 안 되고 숫자는 읽는 음절로 근사해야 한다 → Task 3에 테스트.
2. **녹화 영상이 대본보다 짧을 때**: 마지막 프레임을 정지 화면으로 늘려 음성 길이에 맞춘다. 영상이 끊기거나 검은 화면이 나오면 안 된다 → Task 9에 테스트.
3. **TTS나 녹화 하나가 실패할 때**: 해당 슬롯만 `failed`로 기록하고 나머지 슬롯은 계속 만든다. 워크플로 전체가 실패로 끝나면 안 된다 → Task 10에 테스트.
4. **모델이 금지 표현이나 6어절 넘는 자막을 낼 때**: 품질 검사가 잡고 재작성 피드백에 구체적 사유가 들어간다 → Task 4, Task 6에 테스트.
5. **같은 주를 다시 실행할 때**: 이미 완료된 슬롯은 건너뛰고 실패한 슬롯만 다시 만든다(멱등) → Task 10에 테스트.

---

## 파일 구조

```
pyproject.toml                    의존성, pytest 설정
.gitignore                        *.mp4 *.wav runs/**/raw/ 등
config.yaml                       주기, 슬롯 수, TTS 음성, 말하기 속도, 경로
brand/voice.md                    계정 화자와 말투, 공통 금지어
apps/<app_id>.yaml                앱 프로필 7개
scenarios/web/<app_id>/*.yaml     웹 녹화 시나리오 (Playwright 단계 목록)
scenarios/android/<app_id>/*.yaml Maestro 플로
assets/fonts/Pretendard-Bold.otf  자막 폰트 (OFL), LICENSE 포함
assets/music/*.mp3, LICENSES.md   배경음악과 출처
assets/fixtures/prescription.png  약알림 녹화용 가짜 처방전
assets/mockups/dasion/*.png       다시온 목업 이미지 (dasion 저장소 docs에서 복사)
agent/
  __init__.py
  models.py        pydantic 모델 (AppProfile, Scenario, PlanSlot, Beat, Hook, ReelDraft, GateResult, SlotResult)
  config.py        load_config, load_apps
  planner.py       plan_week (결정적, LLM 없음)
  quality/
    __init__.py
    ko_text.py     syllables, speak_seconds, eojeol_count
    hook_ko.py     score_hook
    beats_ko.py    check_beats
    slop_ko.json   AI 티 나는 한국어 표현 목록
    human_ko.py    normalize_typography, find_slop
    gate.py        run_gate
  scriptwriter.py  build_system_prompt, draft_reel, write_reel
  record/
    __init__.py
    web.py         record_web
    android.py     android_commands, record_android
    apk.py         fetch_apk
    mockup.py      mockup_video
  voice.py         TTSEngine 프로토콜, GoogleTTS, FakeTTS, synthesize_beats
  compose.py       build_ass, fit_video, compose_reel, probe
  produce.py       produce_week, CLI 진입점
tests/             모듈별 test_*.py, tests/fixtures/
.github/workflows/produce.yml
```

---

### Task 1: 프로젝트 뼈대, 데이터 모델, 설정 로더

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `config.yaml`, `agent/__init__.py`, `agent/models.py`, `agent/config.py`
- Test: `tests/test_config.py`, `tests/fixtures/apps/sample.yaml`

**Interfaces:**
- Produces:
  - `models.py`:
    - `ApkSource(repo: str, tag: str, asset: str)`
    - `Scenario(id: str, kind: Literal["web","android","mockup"], file: str, shows: str, apk: ApkSource | None = None, fixtures: list[str] = [])`. `shows`는 시나리오가 화면에 보여 주는 기능을 한 줄로 쓴 것이고, 대본 작성에 쓰인다. `kind == "android"`이면 `apk`가 필수다(없으면 검증 오류).
    - `AppProfile(id, name, package, audience: str, problems: list[str], features: list[str], banned_phrases: list[str], tone: str, music_mood: Literal["calm","bright","warm"], link: str, weight: float = 1.0, max_per_two_weeks: int | None = None, scenarios: list[Scenario])`
    - `PlanSlot(week: str, index: int, day: str, app_id: str, problem: str, scenario_id: str, hook_formula_hint: str)`
    - `Hook(formula: str, spoken: str, on_screen: str)`
    - `Beat(spoken: str, on_screen: str)`
    - `ReelDraft(hooks: list[Hook] (3개), chosen: int, beats: list[Beat], caption: str, hashtags: list[str] (3개))`. `beats[0]`이 선택한 훅의 spoken·on_screen과 같다.
    - `GateResult(passed: bool, hook_score: float, total_seconds: float, reasons: list[str])`
    - `SlotResult(slot: PlanSlot, status: Literal["done","failed","skipped"], reason: str = "", attempts: int = 0)`
  - `config.py`:
    - `Config` (pydantic): `slots_per_week=5`, `days=["mon","tue","wed","thu","fri"]`, `syllables_per_minute=330`, `target_seconds=30`, `min_seconds=15`, `max_seconds=45`, `hook_pass=50`, `max_attempts=3`, `tts_voice="ko-KR-Neural2-A"`, `tts_speaking_rate=0.95`, `model="claude-opus-5-5"`, `skills_dir=".claude/skills"`, `runs_dir="runs"`
    - `load_config(path: Path) -> Config`
    - `load_apps(dir: Path) -> dict[str, AppProfile]`

- [ ] **Step 1:** `pyproject.toml` 작성. 패키지 `agent`, Python `>=3.12`. 의존성은 `anthropic`, `pydantic>=2`, `pyyaml`, `google-cloud-texttospeech`, `playwright`, 개발용으로 `pytest`. `.gitignore`에 `*.mp4`, `*.wav`, `*.mp3`(단 `assets/music/*.mp3`는 `!`로 포함), `runs/**/raw/`, `.venv/`를 넣는다.
- [ ] **Step 2: 실패하는 테스트 작성** `tests/test_config.py`

```python
def test_load_config_defaults(tmp_path):
    p = tmp_path / "c.yaml"; p.write_text("slots_per_week: 5\n")
    c = load_config(p)
    assert c.hook_pass == 50 and c.max_attempts == 3 and c.tts_voice == "ko-KR-Neural2-A"

def test_load_apps_reads_profiles():
    apps = load_apps(Path("tests/fixtures/apps"))
    a = apps["sample"]
    assert a.scenarios[0].kind == "web" and a.banned_phrases == ["치료"]

def test_load_apps_rejects_unknown_scenario_kind(tmp_path):
    (tmp_path / "x.yaml").write_text("id: x\n...scenarios: [{id: s, kind: ios, file: f, shows: y}]")
    with pytest.raises(ValidationError): load_apps(tmp_path)
```

- [ ] **Step 3:** `pytest tests/test_config.py -v` → 함수 없음으로 FAIL
- [ ] **Step 4:** `models.py`, `config.py` 구현. 앱 YAML 파일 이름과 `id`가 다르면 `ValueError`.
- [ ] **Step 5:** `pytest tests/test_config.py -v` → PASS
- [ ] **Step 6:** 커밋 `feat: project skeleton, models and config loader`

---

### Task 2: 앱 프로필 7개, 말투, 자산

**Files:**
- Create: `apps/dresscode.yaml`, `apps/dasion.yaml`, `apps/drugalert.yaml`, `apps/malbut.yaml`, `apps/pickit.yaml`, `apps/skyletter.yaml`, `apps/pointclock.yaml`, `brand/voice.md`, `assets/fonts/Pretendard-Bold.otf` + `assets/fonts/LICENSE.txt`, `assets/music/` (곡 3개: calm, bright, warm) + `assets/music/LICENSES.md`, `assets/fixtures/prescription.png`, `assets/mockups/dasion/*.png`
- Test: `tests/test_profiles.py`

**Interfaces:**
- Consumes: `load_apps` (Task 1)
- Produces: 앱 id 7개 `dresscode, dasion, drugalert, malbut, pickit, skyletter, pointclock`. 이후 모든 태스크가 이 id를 쓴다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_all_seven_apps_load():
    apps = load_apps(Path("apps"))
    assert set(apps) == {"dresscode","dasion","drugalert","malbut","pickit","skyletter","pointclock"}

def test_dasion_only_mockups():
    assert all(s.kind == "mockup" for s in load_apps(Path("apps"))["dasion"].scenarios)

def test_pointclock_capped():
    assert load_apps(Path("apps"))["pointclock"].max_per_two_weeks == 1

def test_drugalert_bans_medical_claims():
    assert {"치료","효과 보장","완치"} <= set(load_apps(Path("apps"))["drugalert"].banned_phrases)

def test_every_scenario_file_exists():
    for a in load_apps(Path("apps")).values():
        for s in a.scenarios:
            if s.kind != "mockup": assert Path(s.file).exists(), s.file
```

- [ ] **Step 2:** `pytest tests/test_profiles.py -v` → FAIL
- [ ] **Step 3:** 앱 저장소(`/home/user/<저장소>` 또는 Actions에서 체크아웃한 경로)의 README와 스토어 문구(`docs/play-store` 등)를 읽고 프로필을 채운다. `features`에는 저장소에 실제로 있는 기능만 쓴다. 이 태스크에서는 다시온을 뺀 모든 앱을 `scenarios: []`로 둔다. pickit과 drugalert 시나리오는 Task 8에서 파일과 함께 추가한다. 다시온은 `kind: mockup` 시나리오 하나에 `file: assets/mockups/dasion`을 둔다.
- [ ] **Step 4:** `brand/voice.md` 작성. 화자는 차분한 30대 존댓말("~해요" 체). 금지는 과장 감탄사, "여러분 안녕하세요" 같은 인사, "꿀팁 대방출" 같은 자극 표현. 문장은 짧게, 숫자를 구체적으로 쓴다.
- [ ] **Step 5:** 폰트는 Pretendard 공식 릴리스에서 받는다. 음원은 CC0 또는 상업 이용이 허용된 라이선스(Pixabay Content License 등)로 3곡을 받고, `LICENSES.md`에 출처 URL과 라이선스를 적는다. 가짜 처방전 이미지는 PIL로 생성한다(가상 약 이름 "가나다정 500mg 1일 3회 식후 30분 7일분", 실명·병원명 없음). 다시온 목업은 dasion 저장소 `dasion/docs`의 이미지 중 실제 인물 사진이 아닌 것만 복사한다. 없으면 이 슬롯은 비활성(`scenarios: []`)으로 두고 커밋 메시지에 적는다.
- [ ] **Step 6:** `pytest tests/test_profiles.py -v` → PASS
- [ ] **Step 7:** 커밋 `feat: app profiles, brand voice and assets`

---

### Task 3: 한국어 텍스트 측정 (`ko_text.py`)

**Files:**
- Create: `agent/quality/__init__.py`, `agent/quality/ko_text.py`
- Test: `tests/quality/test_ko_text.py`

**Interfaces:**
- Produces:
  - `syllables(text: str) -> int`: 한글 음절 수 + 숫자를 읽는 음절 수 근사 + 영문 단어당 2음절. 문장 부호와 공백은 0.
  - `speak_seconds(text: str, spm: int = 330) -> float` = `syllables(text) / spm * 60`
  - `eojeol_count(text: str) -> int`: 공백으로 나눈 어절 수

숫자 읽기 근사(구현할 알고리즘): 연속된 숫자 덩어리(콤마 포함)를 정수로 보고, 0이 아닌 자리마다 "숫자 이름 1음절 + 자릿수 이름 1음절"로 센다. 일의 자리는 자릿수 이름이 없다. 일의 자리가 아닌 곳의 숫자가 1이면 숫자 이름을 생략한다("십", "백"). 예: "4200" → 사천이백 = 4, "10" → 십 = 1, "4" → 사 = 1. 만 이상은 네 자리씩 끊어 같은 규칙을 적용하고 "만"/"억" 1음절을 더한다. ":"로 이어진 시각("8:00")은 "여덟 시"로 보고 3음절. 콤마는 무시한다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_hangul_syllables(): assert syllables("부모님 약 드셨는지") == 8
def test_punctuation_ignored(): assert syllables("전화하세요?!") == 5
def test_number_reading(): assert syllables("4,200원") == 5      # 사천이백 + 원
def test_ten(): assert syllables("10일") == 2                    # 십 + 일
def test_clock_time(): assert syllables("8:00") == 3
def test_english_word(): assert syllables("Point-Clock 앱") == 5  # 2단어×2 + 앱
def test_speak_seconds(): assert speak_seconds("가" * 55, spm=330) == pytest.approx(10.0)
def test_eojeol(): assert eojeol_count("약 먹는 거 깜빡했어요") == 4
```

- [ ] **Step 2:** `pytest tests/quality/test_ko_text.py -v` → FAIL
- [ ] **Step 3:** 구현. 한글 음절은 `가-힣` 범위.
- [ ] **Step 4:** PASS 확인
- [ ] **Step 5:** 커밋 `feat: korean syllable and speaking-time measurement`

---

### Task 4: 한국어 훅 점수, 비트 검사, AI 티 검사

**Files:**
- Create: `agent/quality/hook_ko.py`, `agent/quality/beats_ko.py`, `agent/quality/slop_ko.json`, `agent/quality/human_ko.py`
- Test: `tests/quality/test_hook_ko.py`, `tests/quality/test_beats_ko.py`, `tests/quality/test_human_ko.py`

**Interfaces:**
- Consumes: `syllables`, `speak_seconds`, `eojeol_count` (Task 3), `Beat` (Task 1)
- Produces:
  - `score_hook(text: str) -> tuple[float, dict[str, float]]`: 총점 0~100과 항목별 점수
  - `check_beats(beats: list[Beat], spm: int, min_s: float, max_s: float) -> tuple[float, list[str]]`: 총 길이(초)와 위반 사유 목록(한국어 문장)
  - `normalize_typography(text: str) -> str`: em dash(—)는 쉼표로, en dash(–)는 하이픈으로, 곡선 따옴표는 직선으로, 줄임표 문자(…)는 "..."로 바꾸고, 보이지 않는 문자(U+200B~U+200D, U+FEFF, U+00A0)를 지운다
  - `find_slop(text: str) -> list[str]`: `slop_ko.json`에 있는 표현 중 들어 있는 것

훅 점수 가중치(합 100). 각 항목은 0~1 점수에 가중치를 곱한다.

| 항목 | 가중치 | 1점 조건 |
|---|---|---|
| LENGTH | 25 | 8~22음절. 범위 밖이면 1음절마다 0.1씩 감점 |
| SPECIFIC | 20 | 숫자, 금액, 시간, 횟수 중 하나 이상 |
| ADDRESS | 20 | 시청자에게 말 걸기: "~세요?", "~나요?", "혹시", "당신", "~하신 분" |
| STAKES | 20 | 손실·대가·감정 단어 사전 중 하나 이상 (`hook_ko.py`의 `STAKE_WORDS`: 깜빡, 날린, 놓친, 후회, 매번, 걱정, 몰라서, 손해, 지각, 잊 …) |
| CURIOSITY | 15 | 물음표, "이유", "방법", "이것", "딱 하나", "아무도" 중 하나 |

`slop_ko.json`에 든 표현이 훅에 있으면 총점에서 20점을 뺀다(최소 0).

비트 검사 위반 사유:
- 훅(첫 비트)이 3초를 넘으면 `"훅이 {x:.1f}초로 3초를 넘습니다"`
- 비트가 4초를 넘으면 `"{i}번째 비트가 {x:.1f}초로 4초를 넘습니다"`
- 화면 자막이 6어절을 넘으면 `"{i}번째 화면 자막이 {n}어절로 6어절을 넘습니다"`
- 전체 길이가 범위를 벗어나면 `"전체 {x:.1f}초가 {min}~{max}초 범위를 벗어납니다"`
- 루프: 마지막 비트에 훅의 2음절 이상 어절이 하나도 없으면 `"마지막 비트가 훅의 단어를 반복하지 않습니다(루프 없음)"`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_good_korean_hooks_pass():
    assert score_hook("부모님 약 드셨는지 매번 전화하세요?")[0] >= 50
    assert score_hook("약 먹는 거 깜빡해서 4만 원 날린 적 있으세요?")[0] >= 70

def test_generic_hook_fails():
    assert score_hook("좋은 앱을 소개합니다.")[0] < 50

def test_slop_penalty():
    base = score_hook("매번 메뉴 고민하세요?")[0]
    assert score_hook("매번 메뉴 고민하세요? 혁신적인")[0] <= base - 20 + 1

def test_long_hook_flagged():
    beats = [Beat(spoken="가"*20, on_screen="훅"), *[Beat(spoken="나"*10, on_screen="본문")]*5]
    _, reasons = check_beats(beats, 330, 15, 45)
    assert any("3초를 넘습니다" in r for r in reasons)

def test_too_many_eojeol_flagged():
    beats = [Beat(spoken="짧은 훅", on_screen="하나 둘 셋 넷 다섯 여섯 일곱")]
    assert any("6어절" in r for r in check_beats(beats, 330, 0, 999)[1])

def test_loop_detected():
    beats = [Beat(spoken="약 깜빡하세요?", on_screen="약 깜빡?"), Beat(spoken="이제 약 깜빡 안 해요", on_screen="끝")]
    assert not any("루프" in r for r in check_beats(beats, 330, 0, 999)[1])

def test_normalize_typography():
    assert normalize_typography("좋아요—정말​ “진짜”") == '좋아요, 정말 "진짜"'

def test_find_slop():
    assert "혁신적인" in find_slop("혁신적인 앱")
```

- [ ] **Step 2:** FAIL 확인 `pytest tests/quality -v`
- [ ] **Step 3:** 구현. `slop_ko.json`에는 최소 30개 표현을 넣는다(예: 혁신적인, 획기적인, 게임 체인저, 놀라운, 완벽한 솔루션, 당신의 삶을 바꿀, 단 하나의 앱, 지금 바로 다운로드, ~의 세계로, 여정, 한 단계 업그레이드 …).
- [ ] **Step 4:** PASS 확인
- [ ] **Step 5:** 커밋 `feat: korean hook score, beat checks and slop filter`

---

### Task 5: 품질 게이트 (`gate.py`)

**Files:**
- Create: `agent/quality/gate.py`
- Test: `tests/quality/test_gate.py`

**Interfaces:**
- Consumes: Task 3, 4 함수, `ReelDraft`, `AppProfile`, `Config`
- Produces: `run_gate(draft: ReelDraft, app: AppProfile, cfg: Config) -> GateResult`

판정: 선택한 훅 점수 < `cfg.hook_pass`, `check_beats` 위반, 대본·자막·캡션 어디든 `app.banned_phrases` 또는 `brand/voice.md` 공통 금지어 포함, `find_slop` 결과 존재, `hashtags`가 3개가 아님, `beats[0].spoken != hooks[chosen].spoken` 중 하나라도 있으면 실패다. `reasons`에 모두 담는다. 게이트를 돌리기 전에 모든 텍스트에 `normalize_typography`를 적용한다.

- [ ] **Step 1: 실패하는 테스트 작성** (`tests/fixtures/drafts/good.json`, `banned.json` 픽스처 포함)

```python
def test_good_draft_passes(cfg, pickit): assert run_gate(load_draft("good.json"), pickit, cfg).passed
def test_banned_phrase_reported(cfg, drugalert):
    r = run_gate(load_draft("banned.json"), drugalert, cfg)
    assert not r.passed and any("치료" in x for x in r.reasons)
def test_hook_mismatch_reported(cfg, pickit):
    d = load_draft("good.json"); d.beats[0].spoken = "다른 문장"
    assert any("훅" in x for x in run_gate(d, pickit, cfg).reasons)
```

- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS 확인
- [ ] **Step 5:** 커밋 `feat: quality gate combining korean checks`

---

### Task 6: 대본 작성기 (`scriptwriter.py`)

**Files:**
- Create: `agent/scriptwriter.py`
- Test: `tests/test_scriptwriter.py`

**Interfaces:**
- Consumes: `run_gate` (Task 5), 모델들
- Produces:
  - `build_system_prompt(cfg: Config) -> str`: 고정 부분만 담는다. `ig-reel/SKILL.md`, `ig-reel/hooks.json`, `ig-caption/SKILL.md`, `ig-human/SKILL.md` 원문과 `brand/voice.md`, 그리고 한국어 적용 지침이다. 날짜 같은 가변값은 넣지 않는다(캐시 유지).
  - `draft_reel(client, cfg: Config, app: AppProfile, slot: PlanSlot, feedback: list[str]) -> ReelDraft`: 사용자 메시지에 앱 프로필 YAML, 슬롯, 시나리오의 `shows`, 이전 시도의 실패 사유(`feedback`)를 담는다.
  - `write_reel(client, cfg, app, slot) -> tuple[ReelDraft | None, GateResult, int]`: 최대 `cfg.max_attempts`회 `draft_reel` 후 `run_gate`를 반복한다. 통과하면 (draft, result, 시도 수), 실패하면 (None, 마지막 result, 시도 수).

시스템 프롬프트의 한국어 적용 지침(정확한 내용):
- 모든 출력은 한국어. 영어 스킬 규칙의 "6 words"는 "6어절", "165 wpm"은 "분당 330음절"로 읽는다.
- "Never publish" 규칙은 이 파이프라인에서 적용하지 않는다(게시는 별도 승인 단계가 맡음).
- 대본은 시나리오가 화면에 보여 주는 기능(`shows`)만 말한다. 앱에 없는 기능, 수치, 후기를 만들지 않는다.
- CTA는 하나만, "프로필 링크"로 보낸다. 캡션의 해시태그는 정확히 3개.
- 훅은 앱 이름이 아니라 시청자의 문제로 시작한다.

API 호출(정확한 형태):

```python
resp = client.beta.messages.parse(
    model=cfg.model, max_tokens=16000,
    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
    output_config={"effort": "medium"},
    cache_control={"type": "ephemeral"},
    system=build_system_prompt(cfg),
    messages=[{"role": "user", "content": user_msg}],
    output_format=ReelDraft,
)
if resp.stop_reason == "refusal": raise ScriptRefused(resp.stop_details)
return resp.parsed_output
```

- [ ] **Step 1: 실패하는 테스트 작성.** 가짜 클라이언트(`FakeClient`, `beta.messages.parse`가 준비된 `ReelDraft` 목록을 순서대로 돌려준다)를 쓴다.

```python
def test_retries_with_feedback_until_pass(cfg, pickit, slot):
    fake = FakeClient([bad_draft(), good_draft()])
    draft, gate, attempts = write_reel(fake, cfg, pickit, slot)
    assert gate.passed and attempts == 2
    assert "3초를 넘습니다" in fake.calls[1]["messages"][0]["content"]

def test_gives_up_after_max_attempts(cfg, pickit, slot):
    draft, gate, attempts = write_reel(FakeClient([bad_draft()]*3), cfg, pickit, slot)
    assert draft is None and attempts == 3 and not gate.passed

def test_system_prompt_is_stable(cfg):
    assert build_system_prompt(cfg) == build_system_prompt(cfg)
    assert "6어절" in build_system_prompt(cfg)

def test_refusal_counts_as_failed_attempt(cfg, pickit, slot): ...
```

- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3:** 구현. `ScriptRefused`는 재시도 1회로 셈하고 사유 `"모델이 거절했습니다: {category}"`를 남긴다.
- [ ] **Step 4:** PASS 확인
- [ ] **Step 5:** 실제 API 확인(비용 발생, 1회): `ANTHROPIC_API_KEY`가 있으면 `python -m agent.scriptwriter --app pickit --dry` 로 대본 1개를 만들어 `runs/manual/`에 저장하고 게이트 결과를 출력한다. 키가 없으면 이 단계는 건너뛰었다고 보고한다.
- [ ] **Step 6:** 커밋 `feat: claude scriptwriter with gate-driven retries`

---

### Task 7: 주간 계획 (`planner.py`)

**Files:**
- Create: `agent/planner.py`
- Test: `tests/test_planner.py`

**Interfaces:**
- Consumes: `AppProfile`, `Config`, `PlanSlot`
- Produces: `plan_week(apps: dict[str, AppProfile], cfg: Config, week: str, history: list[PlanSlot], only_apps: list[str] | None = None) -> list[PlanSlot]`

규칙(결정적, 무작위 없음):
1. 후보는 시나리오가 하나 이상 있는 앱이다. `only_apps`가 있으면 그 앱만 쓴다(1단계는 `["pickit","drugalert"]`).
2. 슬롯마다 "최근 사용이 가장 오래된" 앱을 고른다. 동률이면 `weight`가 큰 앱, 그다음 id 알파벳순이다. 직전 슬롯과 같은 앱은 제외한다(후보가 하나뿐이면 허용).
3. `max_per_two_weeks`가 있는 앱은 이번 주와 지난주 history를 합쳐 한도를 넘지 않게 한다.
4. 문제(`problem`)와 시나리오도 같은 방식으로 가장 오래 안 쓴 것을 고른다.
5. `hook_formula_hint`는 `ig-reel/hooks.json`의 공식 id를 순서대로 돌리되, 최근 4슬롯에 쓴 공식은 건너뛴다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_five_slots_no_back_to_back(apps, cfg):
    s = plan_week(apps, cfg, "2026-W50", [])
    assert len(s) == 5 and all(a.app_id != b.app_id for a, b in zip(s, s[1:]))

def test_pointclock_cap_across_weeks(apps, cfg):
    w1 = plan_week(apps, cfg, "2026-W50", [])
    w2 = plan_week(apps, cfg, "2026-W51", w1)
    assert sum(x.app_id == "pointclock" for x in w1 + w2) <= 1

def test_only_apps(apps, cfg):
    assert {x.app_id for x in plan_week(apps, cfg, "2026-W50", [], ["pickit","drugalert"])} == {"pickit","drugalert"}

def test_deterministic(apps, cfg):
    assert plan_week(apps, cfg, "2026-W50", []) == plan_week(apps, cfg, "2026-W50", [])
```

- [ ] **Step 2~4:** FAIL → 구현 → PASS
- [ ] **Step 5:** 커밋 `feat: deterministic weekly planner`

---

### Task 8: 녹화기 (웹, 안드로이드, 목업, APK)

**Files:**
- Create: `agent/record/__init__.py`, `agent/record/web.py`, `agent/record/android.py`, `agent/record/apk.py`, `agent/record/mockup.py`
- Create: `scenarios/web/pickit/menu_yes_no.yaml`, `scenarios/android/drugalert/scan_prescription.yaml`
- Modify: `apps/pickit.yaml`, `apps/drugalert.yaml` (`scenarios`에 위 두 파일 추가. drugalert는 `apk: {repo: dongjincho508/DrugAlert, tag: latest, asset: DrugAlert.apk}`, `fixtures: [assets/fixtures/prescription.png]`)
- Test: `tests/record/test_web.py`, `tests/record/test_android.py`, `tests/record/test_mockup.py`, `tests/fixtures/site/index.html`

**Interfaces:**
- Produces:
  - `record_web(scenario_file: Path, out: Path) -> Path`: 웹 시나리오 YAML 형식은 `{url: str, steps: [{goto: str} | {click: str} | {fill: [selector, text]} | {wait: float} | {scroll: int}]}`이다. `click`은 Playwright 선택자이고 `text=...`도 허용한다. 뷰포트는 360x640, `device_scale_factor=3`, `record_video_size={"width":1080,"height":1920}`이다. 단계 사이에 0.6초를 기다려 사람이 조작하는 속도로 보이게 한다. 결과는 webm을 `out`(mp4)으로 변환한다.
  - `android_commands(apk: Path, flow: Path, remote="/sdcard/rec.mp4") -> list[list[str]]`: 다음 명령을 순서대로 돌려준다. `adb install -r`, `adb shell settings put system screen_off_timeout 600000`, 녹화 시작(`adb shell screenrecord --size 1080x1920 --bit-rate 8000000 --time-limit 120 {remote}`, 백그라운드), `maestro test {flow}`, 녹화 중지(`adb shell pkill -INT screenrecord`), `adb pull {remote}`.
  - `record_android(apk: Path, flow: Path, out: Path, fixtures: list[Path]) -> Path`: fixtures를 `adb push`로 `/sdcard/Pictures/`에 넣고 미디어 스캔을 실행한 다음 위 명령을 실행한다.
  - `fetch_apk(src: ApkSource, dest: Path, token: str) -> Path`: `GH_TOKEN={token} gh release download {tag} -R {repo} -p {asset} -D {dest}`. 이미 있으면 다시 받지 않는다.
  - `mockup_video(images_dir: Path, seconds: float, out: Path) -> Path`: 이미지마다 같은 시간을 주고 천천히 확대(zoompan)해 1080x1920 영상을 만든다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_record_web_local_fixture(tmp_path):   # 로컬 HTML로 Playwright 실제 녹화
    out = record_web(write_scenario(tmp_path, "file://.../tests/fixtures/site/index.html"), tmp_path/"r.mp4")
    assert probe(out)["width"] == 1080 and probe(out)["height"] == 1920 and probe(out)["duration"] > 1

def test_android_commands_order(tmp_path):
    cmds = android_commands(Path("a.apk"), Path("f.yaml"))
    assert cmds[0][:3] == ["adb","install","-r"] and cmds[-1][:2] == ["adb","pull"]
    assert any(c[:2] == ["maestro","test"] for c in cmds)

def test_mockup_video_length(tmp_path):
    out = mockup_video(make_pngs(tmp_path, 3), 9.0, tmp_path/"m.mp4")
    assert abs(probe(out)["duration"] - 9.0) < 0.2
```

(`probe`는 Task 9의 함수다. 이 태스크에서는 `tests/conftest.py`에 ffprobe 기반 임시 헬퍼를 두고, Task 9에서 `compose.probe`로 바꾼다.)

- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3:** 구현과 시나리오 작성
  - `pickit/menu_yes_no.yaml`: `https://pickit.insumore.co.kr`를 열고 YES/NO 질문에 몇 번 답해 메뉴 추천 결과를 보여 준다. 위치 권한 버튼은 누르지 않는다. 선택자는 실제 사이트에서 Playwright로 확인한다.
  - `drugalert/scan_prescription.yaml`(Maestro): 앱 실행 → 앨범 선택 → `prescription.png` 선택 → 인식 결과 카드 → 등록 → 알람 목록 화면. 실제 화면 문구는 DrugAlert 저장소 `app/src/main/res/values/strings.xml`에서 확인한다.
- [ ] **Step 4:** `pytest tests/record -v` → PASS (안드로이드 실제 실행은 Task 11의 워크플로에서 확인한다)
- [ ] **Step 5:** 커밋 `feat: web, android and mockup recorders`

---

### Task 9: TTS와 영상 합성

**Files:**
- Create: `agent/voice.py`, `agent/compose.py`
- Test: `tests/test_voice.py`, `tests/test_compose.py`

**Interfaces:**
- Produces:
  - `class TTSEngine(Protocol): def synth(self, text: str, out: Path) -> Path`
  - `GoogleTTS(voice: str, rate: float)`: `GCP_TTS_CREDENTIALS_JSON`을 임시 파일로 써서 인증한다. LINEAR16 24kHz WAV를 쓴다.
  - `FakeTTS(spm: int)`: `speak_seconds` 길이의 무음 WAV를 만든다(테스트용).
  - `synthesize_beats(engine, beats: list[Beat], out_dir: Path, gap: float = 0.15) -> tuple[Path, list[float]]`: 비트별로 합성하고 사이에 `gap`초 무음을 넣어 이어 붙인다. 결과는 voice.wav 경로와 비트별 시작 시각 목록이다.
  - `probe(path: Path) -> dict` (`width`, `height`, `duration`, `fps`, `vcodec`, `acodec`)
  - `build_ass(beats: list[Beat], starts: list[float], total: float, font: str = "Pretendard") -> str`: 자막 하나에 화면 자막(on_screen)을 크게 넣는다. 위치는 y≈1150 중앙, 좌우 여백 120/230px, 글자 크기 86, 흰 글씨에 검은 외곽선 6px. 첫 자막은 0.00초에 시작한다.
  - `fit_video(raw: Path, seconds: float, out: Path) -> Path`: 9:16로 자른다(가로가 넓으면 가운데를 자르고, 아니면 1080x1920 안에 맞추고 배경은 흐린 같은 영상). 30fps로 바꾸고, 짧으면 마지막 프레임을 정지해 늘리고(`tpad=stop_mode=clone`), 길면 자른다.
  - `compose_reel(video: Path, voice: Path, music: Path, ass: Path, out: Path) -> Path`: 음성은 0dB, 음악은 -20dB에 마지막 1초 페이드아웃. H.264 `-preset medium -crf 20`, AAC 128k, `+faststart`.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_synthesize_beats_starts(tmp_path):
    wav, starts = synthesize_beats(FakeTTS(330), [Beat(spoken="가"*11, on_screen="a")]*3, tmp_path)
    assert starts[0] == 0 and starts[1] == pytest.approx(2.15, abs=0.05)

def test_ass_first_card_at_zero():
    assert "Dialogue: 0,0:00:00.00" in build_ass([Beat(spoken="x", on_screen="훅")], [0.0], 3.0)

def test_fit_video_extends_short_recording(tmp_path):     # Review Focus 2
    out = fit_video(make_color_video(tmp_path, 4.0, 720, 1280), 10.0, tmp_path/"f.mp4")
    p = probe(out); assert (p["width"], p["height"]) == (1080, 1920) and abs(p["duration"] - 10.0) < 0.1

def test_compose_reel_spec(tmp_path):
    p = probe(compose_reel(...))
    assert p["vcodec"] == "h264" and p["acodec"] == "aac" and p["fps"] == 30
```

- [ ] **Step 2~4:** FAIL → 구현 → PASS
- [ ] **Step 5:** 실제 TTS 확인(자격 증명이 있을 때만): `ko-KR-Neural2-A`로 문장 하나를 합성해 들어 보고, 속도 0.95가 차분하게 들리는지 기록한다.
- [ ] **Step 6:** 커밋 `feat: korean tts and ffmpeg reel composer`

---

### Task 10: 제작 오케스트레이터 (`produce.py`)

**Files:**
- Create: `agent/produce.py`
- Test: `tests/test_produce.py`

**Interfaces:**
- Consumes: 앞 태스크 전부
- Produces:
  - `produce_week(cfg: Config, week: str, deps: Deps, only_apps: list[str] | None = None) -> list[SlotResult]`
  - `Deps` 데이터클래스: `client`, `tts: TTSEngine`, `recorders: dict[str, Callable]`(`"web"`, `"android"`, `"mockup"`), `apk_token: str`. 테스트는 가짜를 넣는다.
  - CLI: `python -m agent.produce --week 2026-W50 [--only pickit,drugalert]`. 끝나면 결과 표를 출력하고, 실패 슬롯이 있어도 종료 코드 0이다. 모든 슬롯이 실패하면 1이다.

슬롯 폴더 `runs/<week>/<index>-<app_id>/`에 남기는 것:
- `slot.json`
- `reel.json` (ReelDraft + GateResult + 시도 수)
- `raw/` (녹화, 커밋 안 함)
- `voice.wav`, `subs.ass`, `final.mp4`, `cover.jpg`(1.0초 프레임)
- `status.json` (SlotResult)

주 폴더에는 `plan.json`과 `summary.md`(슬롯별 앱, 훅, 점수, 길이, 상태, 실패 사유)를 남긴다. `history`는 이전 주들의 `plan.json`에서 읽는다.

멱등: `status.json`이 `done`인 슬롯은 건너뛴다. `plan.json`이 있으면 다시 계획하지 않는다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_one_failing_slot_does_not_stop_others(tmp_path, cfg, fake_deps):   # Review Focus 3
    fake_deps.recorders["web"] = boom
    res = produce_week(cfg_with_runs(tmp_path), "2026-W50", fake_deps, ["pickit","drugalert"])
    assert {r.status for r in res} == {"done","failed"}
    assert any("녹화" in r.reason for r in res if r.status == "failed")

def test_rerun_skips_done_slots(tmp_path, cfg, fake_deps):                # Review Focus 5
    produce_week(...); calls_before = fake_deps.client.count
    produce_week(...); assert fake_deps.client.count == calls_before

def test_summary_written(tmp_path, cfg, fake_deps):
    produce_week(...); assert "훅 점수" in (tmp_path/"runs/2026-W50/summary.md").read_text()
```

- [ ] **Step 2~4:** FAIL → 구현 → PASS
- [ ] **Step 5:** 전체 테스트 `pytest -v` → 모두 PASS
- [ ] **Step 6:** 커밋 `feat: weekly production orchestrator`

---

### Task 11: GitHub Actions 워크플로와 실제 dry-run

**Files:**
- Create: `.github/workflows/produce.yml`, `.github/workflows/test.yml`
- Modify: `README.md` (실행 방법, 필요한 시크릿, 1단계 확인 방법)

**Interfaces:**
- Consumes: CLI `python -m agent.produce`

`test.yml`: push와 PR에서 `pytest -v` 실행. ffmpeg 설치와 `playwright install --with-deps chromium`을 포함한다.

`produce.yml`:
- 트리거는 `workflow_dispatch`(입력: `week`, `only`)와 `schedule: cron "0 12 * * 0"`(일요일 21:00 KST)이다. **1단계 동안 schedule은 주석 처리**하고 수동 실행만 한다.
- `runs-on: ubuntu-latest`, timeout 90분. KVM 권한 설정 단계(`/dev/kvm` udev 규칙)를 넣는다.
- 설치: Python 3.12, ffmpeg, Playwright chromium, Maestro(`curl -fsSL https://get.maestro.mobile.dev | bash`), JDK 17.
- `reactivecircus/android-emulator-runner@v2`를 `api-level: 34`, `arch: x86_64`, `target: google_apis`, `profile: pixel_6`, `disable-animations: true`로 실행하고, `script:`에서 `python -m agent.produce --week ${{ inputs.week }} --only ${{ inputs.only }}`를 실행한다.
- 환경변수: `ANTHROPIC_API_KEY`, `GCP_TTS_CREDENTIALS_JSON`, `APP_REPOS_TOKEN`(=`GH_TOKEN`으로도 전달).
- 업로드: `actions/upload-artifact@v4`로 `runs/**/final.mp4`, `runs/**/cover.jpg`, `runs/**/summary.md`를 올린다(보관 14일).
- 커밋: `runs/` 메타데이터(json, md, ass)를 `github-actions[bot]`으로 커밋하고 푸시한다. 영상은 `.gitignore`로 빠진다. 권한은 `contents: write`.

- [ ] **Step 1:** 두 워크플로 작성. `actionlint`가 있으면 돌려 문법 오류가 없는지 확인한다.
- [ ] **Step 2:** 브랜치에 푸시하면 `test.yml`이 통과하는지 확인한다(`gh api repos/dongjincho508/auto_Instargram/actions/runs?branch=<브랜치>`로 상태 확인).
- [ ] **Step 3:** 사용자에게 시크릿 3개 등록을 요청한다. 등록 전에는 이 단계에서 멈추고 무엇이 막혔는지 보고한다.
- [ ] **Step 4:** `workflow_dispatch`로 `week=2026-W50`, `only=pickit,drugalert` 실행: `gh api -X POST repos/dongjincho508/auto_Instargram/actions/workflows/produce.yml/dispatches -f ref=<브랜치> -f inputs[week]=2026-W50 -f inputs[only]=pickit,drugalert`
- [ ] **Step 5:** 완료 기준: 아티팩트에 `final.mp4`가 3개 이상(두 앱 모두 포함) 있고, 각 영상이 1080x1920, 30fps, 15~45초이며, `summary.md`에 훅 점수가 50 이상으로 기록돼 있다. 실패한 슬롯이 있으면 사유를 보고한다.
- [ ] **Step 6:** README 갱신 후 커밋 `ci: production workflow and phase-1 dry run`
- [ ] **Step 7:** 사용자에게 영상 확인을 요청한다. 좋은 대본과 별로인 대본 의견을 받아 `hook_pass` 기준과 `slop_ko.json`, 음성 속도를 조정한다(설계 8절의 "통과 기준 다시 맞추기").

---

## 다음 계획 (2단계, 이 계획 범위 밖)

1단계 영상이 확인되면 다음을 별도 계획으로 쓴다: Cloudflare R2 업로드, 주간 승인 이슈, 인스타그램 게시(컨테이너 생성 → 상태 확인 → 게시, 한도 조회), 토큰 갱신, 인사이트 수집, 주간 분석, 나머지 5개 앱의 시나리오, `approval_mode`와 `PAUSED`.
