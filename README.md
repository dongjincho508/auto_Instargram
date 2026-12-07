# auto_Instargram

앱 7개(PickIt, DrugAlert 등)의 인스타그램 릴스를 주 단위로 자동 제작하는 에이전트입니다.

## 1단계가 하는 일

GitHub Actions에서 수동으로 실행하면 다음을 수행합니다.

1. Claude로 한국어 대본 작성 및 훅 점수 검사 (`hook_pass` 이상만 통과)
2. Google Cloud TTS로 음성 생성, 자막(ass) 생성
3. 앱 스토어 스크린샷으로 화면 구성: 훅 카드(큰 글자) → 비트마다 대본이 고른 스크린샷 카드 → 앱 아이콘 카드.
   스크린샷은 `assets/screens/<앱>/`에 있고, 앱 저장소에서 다시 만들었으면 `python tools/sync_screens.py`로 새로 받습니다.
   (예전 방식인 에뮬레이터·브라우저 실시간 녹화는 `live_recording`을 켰을 때만 씁니다.)
   영상 형식은 주마다 돌아갑니다: demo(앱 시연), scene(AI 상황 사진), compare(전후 비교 카드),
   checklist(체크리스트 카드), quiz(A/B 퀴즈 카드). `config.yaml`의 `formats`에서 고를 수 있습니다.
4. ffmpeg로 `final.mp4`(1080x1920, 30fps, 15~45초)와 `cover.jpg`, `summary.md` 합성
5. 영상은 Artifacts로 업로드하고, `runs/`의 메타데이터(json, md, ass)는 `github-actions[bot]`이 커밋

인스타그램 게시는 하지 않습니다(2단계 범위). 1단계의 목적은 영상 품질 확인입니다.

## 필요한 시크릿

저장소 Settings → Secrets and variables → Actions → New repository secret 에서 3개를 등록합니다.

| 이름 | 용도 | 만드는 방법 |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | 대본 생성 | [Anthropic Console](https://console.anthropic.com) → API Keys → Create Key 후 값을 복사 |
| `GCP_TTS_CREDENTIALS_JSON` | 한국어 음성 합성 | Google Cloud 프로젝트에서 Cloud Text-to-Speech API를 사용 설정 → IAM 및 관리자 → 서비스 계정 생성 → 키 → 키 추가 → JSON. 내려받은 JSON 파일 내용을 **통째로** 붙여넣기 |
| `APP_REPOS_TOKEN` | 앱 소스 저장소 클론 | GitHub → Settings → Developer settings → Fine-grained tokens → Generate. Repository access는 앱 7개 저장소(`dongjincho508/DrugAlert` 등)만 선택하고, Permissions → Repository → Contents를 **Read-only**로 설정 |

### AI 상황 사진 (scene 형식)

TTS와 같은 Google Cloud 서비스 계정으로 Vertex AI Imagen을 씁니다. 처음 한 번 아래를 설정하세요.

1. Google Cloud 콘솔 → API 및 서비스 → 라이브러리에서 **Vertex AI API** 사용 설정
2. IAM 및 관리자 → IAM → TTS용 서비스 계정에 **Vertex AI 사용자(Vertex AI User)** 역할 추가

설정이 없거나 이미지 생성이 실패해도 영상은 만들어지고, 그 장면은 스크린샷으로 대신합니다(`summary.md`의 사유·참고 칸에 표시).
사진은 글자 없이, 얼굴이 보이지 않게(손·뒷모습·사물) 만들도록 프롬프트에 고정해 두었습니다.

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
