# auto_Instargram

앱 7개(PickIt, DrugAlert 등)의 인스타그램 릴스를 주 단위로 자동 제작하는 에이전트입니다.

## 1단계가 하는 일

GitHub Actions에서 수동으로 실행하면 칸마다 다음을 수행합니다.

1. **기획:** 주간 기둥(`config.yaml`의 `weekly_pillars`)에 맞춰 Claude가 아이디어 후보 5개를 만들고 점수를 매깁니다(공유 30·저장 25·훅 25·새로움 10·앱 적합 10, 70점 통과). 가장 높은 후보를 `idea.json`에 남깁니다.
   - `news`: 웹 검색으로 정부·언론 출처를 찾은 뒤에만 씁니다. 출처가 없으면 그 칸은 `list`로 바뀝니다.
   - `list`: "찐 추천 N가지"처럼 저장할 만한 목록
   - `dont`: "이거 하지 마세요"처럼 흔한 실수 바로잡기
   - `relate`: 5~12초 공감 장면(릴스만, 카드뉴스 없음)
2. **스토리보드:** 장면 템플릿 9종(title, point, table, chat, stat, dont, screen, cta, source)으로 장면별 대사와 화면 글자를 씁니다(`storyboard.json`). 앱은 마지막 screen·cta 장면에 한 번만 나옵니다.
3. **음성:** Google Cloud TTS(한국어 여성 음성)
4. **모션그래픽:** HTML 템플릿을 Playwright로 한 프레임씩 찍어 `final.mp4`(1080x1920, 30fps)와 `cover.jpg`를 만듭니다. 글자가 칸을 넘치면 스토리보드를 한 번 고쳐 다시 만듭니다.
   앱 화면은 스토어 스크린샷에서 앱 UI 부분만 잘라 씁니다(`apps/*.yaml`의 `crops`). 스크린샷은 `assets/screens/<앱>/`에 있고 `python tools/sync_screens.py`로 새로 받습니다.
5. **카드뉴스:** 같은 장면으로 `carousel/01.png`…(1080x1350)
6. **캡션:** `caption.txt`(첫 줄, 본문, 해시태그 3개)를 쓰고 ig-caption 검사기로 확인합니다.
7. 결과물은 Artifacts로 업로드하고, `summary.md`에 칸별 기둥·아이디어·점수·출처 수·길이·카드 장수·상태를 적습니다.

인스타그램 게시는 하지 않습니다(2단계 범위). 1단계의 목적은 품질 확인입니다.

## 필요한 시크릿

저장소 Settings → Secrets and variables → Actions → New repository secret 에서 3개를 등록합니다.

| 이름 | 용도 | 만드는 방법 |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | 대본 생성 | [Anthropic Console](https://console.anthropic.com) → API Keys → Create Key 후 값을 복사 |
| `GCP_TTS_CREDENTIALS_JSON` | 한국어 음성 합성 | Google Cloud 프로젝트에서 Cloud Text-to-Speech API를 사용 설정 → IAM 및 관리자 → 서비스 계정 생성 → 키 → 키 추가 → JSON. 내려받은 JSON 파일 내용을 **통째로** 붙여넣기 |
| `APP_REPOS_TOKEN` | 앱 소스 저장소 클론 | GitHub → Settings → Developer settings → Fine-grained tokens → Generate. Repository access는 앱 7개 저장소(`dongjincho508/DrugAlert` 등)만 선택하고, Permissions → Repository → Contents를 **Read-only**로 설정 |

## 수동 실행

1. 저장소의 Actions 탭 → 왼쪽에서 **produce** 선택 → **Run workflow**
2. `week`에 `2026-W50` 같은 ISO 주차를 입력 (필수)
3. `only`는 비우면 7개 앱 전체, 일부만 만들려면 쉼표로 구분한 앱 id (예: `pickit,drugalert`)
4. `workflow_dispatch` 워크플로는 파일이 **기본 브랜치에 머지된 뒤에야** Actions UI에 나타나고 API로 실행할 수 있습니다. 먼저 기본 브랜치에 머지하세요. 이후 다른 브랜치로 시험할 때는 `gh workflow run produce.yml --ref <브랜치> -f week=2026-W50 -f only=pickit,drugalert` 를 사용합니다.
5. 실행 시간은 에뮬레이터 부팅 포함 수십 분이며, 제한은 90분입니다.

로컬에서는 저장소 루트에서 `python -m agent.produce --week 2026-W50 --only pickit,drugalert` 로 실행합니다.
테스트는 `pip install -e '.[dev]'` 후 `pytest -q` (ffmpeg와 Playwright chromium 필요)이며, push와 PR마다 `test` 워크플로가 실행합니다.

## 결과 확인

실행 페이지(Actions → 해당 run) 맨 아래 **Artifacts**에서 `produce-<week>`를 내려받습니다.
압축을 풀면 `final.mp4`(미리보기 영상), `cover.jpg`, `summary.md`(훅 점수와 실패 슬롯 사유)가 있습니다. 보관 기간은 14일입니다.

## 알려진 임시 상태

- `assets/music`의 배경음악은 직접 생성한 임시 음원입니다. **실제 게시 전에 라이선스가 있는 곡으로 교체해야 합니다.**
- PickIt, DrugAlert 시나리오는 첫 실행 전까지 검증되지 않았습니다. 첫 dry run에서 실패하는 슬롯이 있으면 `summary.md`의 사유를 보고 수정합니다.
- 주간 자동 실행(`schedule`)은 1단계 동안 `produce.yml`에서 주석 처리되어 있습니다.
