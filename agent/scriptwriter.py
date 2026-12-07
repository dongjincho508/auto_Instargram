"""Claude scriptwriter: drafts a ReelDraft and retries until the quality gate passes."""
import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from agent.config import Config, load_apps, load_config
from agent.models import AppProfile, GateResult, PlanSlot, ReelDraft
from agent.models import Beat
from agent.quality.gate import normalize_draft, run_gate
from agent.quality.hook_ko import HOOK_MAX_SYL, HOOK_MIN_SYL, score_hook
from agent.quality.ko_text import speak_seconds, syllables

_SKILL_FILES = [
    "ig-reel/SKILL.md",
    "ig-reel/hooks.json",
    "ig-caption/SKILL.md",
    "ig-human/SKILL.md",
]

KOREAN_GUIDANCE = """# 한국어 적용 지침

- 모든 출력은 한국어로 쓴다. 영어 스킬 규칙의 "6 words"는 "6어절", "165 wpm"은 "분당 330음절"로 읽는다.
- "Never publish" 규칙은 이 파이프라인에서 적용하지 않는다. 게시는 별도 승인 단계가 맡는다.
- 대본은 시나리오가 화면에 보여 주는 기능(`shows`)만 말한다. 앱에 없는 기능, 수치, 후기를 만들지 않는다.
- CTA는 하나만 쓰고 "프로필 링크"로 보낸다. 캡션의 해시태그는 정확히 3개다.
- 훅은 앱 이름이 아니라 시청자의 문제로 시작한다.

## 반드시 지킬 숫자 (자동 검사로 걸러진다)

- 선택한 훅 대사(spoken): 공백과 문장부호를 빼고 8~16음절. 3초 안에 말할 수 있어야 한다.
  숫자는 읽는 소리로 센다. 예: "3회"는 "삼회"로 2음절, "4,200원"은 5음절.
- 훅 점수는 100점 중 50점 이상이어야 하며, 다음 다섯 가지로 매긴다. 길이를 지키고 나머지 넷 중 셋 이상을 넣는다.
  1. 길이(25점): 위의 8~16음절
  2. 구체적인 숫자(20점): "3일", "10분" 같은 숫자나 "세 번", "두 알" 같은 수량
  3. 시청자에게 말 걸기(20점): "~세요?", "~나요?", "~셨죠?", "혹시" 같은 존댓말 질문
  4. 손해·불편(20점): 깜빡, 놓친, 잊, 매번, 낭비, 걱정, 후회, 늦 같은 단어
  5. 궁금증(15점): 물음표, "이유", "방법"
  좋은 예: "하루 세 번 약, 또 잊으셨죠?" / "점심 메뉴 정하다 10분 날리셨죠?"
- 모든 비트 대사: 22음절 이하(4초 이내). 길면 두 비트로 나눈다.
- 모든 자막(on_screen): 6어절 이하.
- 전체 대사 길이: 15~45초(약 85~245음절). 비트는 6~9개가 알맞다.
- beats[0]은 선택한 훅과 대사(spoken)와 자막(on_screen)이 글자 하나까지 같아야 한다.
- 마지막 비트는 훅의 핵심 단어를 다시 써서 처음으로 이어지게 한다.

## 화면 고르기 (화면 목록이 있을 때)

- 영상은 앱 스토어 스크린샷으로 만든다. 각 비트의 `screen`에 그 비트 대사가 말하는 내용이 보이는 화면 번호를 적는다.
- 첫 비트(훅)는 화면 없이 큰 글자만, 마지막 비트(CTA)는 앱 아이콘만 나온다. 두 비트의 `screen`은 null로 둔다.
- 대사는 고른 화면에 실제로 보이는 기능만 말한다. 같은 화면을 세 비트 넘게 연달아 쓰지 않는다.
"""


class ScriptRefused(Exception):
    """The model refused to write the script."""


class ScriptUnreadable(Exception):
    """The response carried no parsed draft (truncation or parse failure)."""


def build_system_prompt(cfg: Config) -> str:
    """Fixed content only (no dates) so the prompt cache stays valid."""
    skills = Path(cfg.skills_dir)
    parts = ["# Instagram Reel 대본 작성기\n"]
    for rel in _SKILL_FILES:
        text = (skills / rel).read_text(encoding="utf-8")
        parts.append(f"<file path=\"{rel}\">\n{text}\n</file>\n")
    voice = Path("brand/voice.md").read_text(encoding="utf-8")
    parts.append(f"<file path=\"brand/voice.md\">\n{voice}\n</file>\n")
    parts.append(KOREAN_GUIDANCE)
    return "\n".join(parts)


def _scenario_shows(app: AppProfile, slot: PlanSlot) -> str:
    for sc in app.scenarios:
        if sc.id == slot.scenario_id:
            if sc.kind != "screens":
                return sc.shows
            listing = "\n".join(f"- {i}: {s.shows}" for i, s in enumerate(sc.screens))
            return (f"{sc.shows}\n\n### 화면 목록 (각 비트의 screen에 번호를 적으세요)\n{listing}\n")
    return "시나리오 없음"


def _build_user_message(
    app: AppProfile, slot: PlanSlot, feedback: list[str], previous: ReelDraft | None = None
) -> str:
    app_yaml = yaml.safe_dump(app.model_dump(mode="json"), allow_unicode=True, sort_keys=False)
    msg = (
        f"## 앱 프로필\n```yaml\n{app_yaml}```\n\n"
        f"## 슬롯\n"
        f"- 주차: {slot.week}\n- 요일: {slot.day}\n- 앱: {slot.app_id}\n"
        f"- 문제: {slot.problem}\n- 시나리오: {slot.scenario_id or '없음'}\n"
        f"- 훅 공식 힌트: {slot.hook_formula_hint}\n\n"
        f"## 화면에 보여 주는 기능(shows)\n{_scenario_shows(app, slot)}\n"
    )
    if feedback:
        bullets = "\n".join(f"- {r}" for r in feedback)
        msg += f"\n## 이전 시도의 실패 사유 (모두 고쳐서 다시 쓰세요)\n{bullets}\n"
    if previous is not None:
        prev = json.dumps(previous.model_dump(), ensure_ascii=False, indent=1)
        msg += (
            "\n## 이전 초안 (좋은 부분은 살리고 실패 사유만 고치세요)\n"
            f"```json\n{prev}\n```\n"
        )
    return msg


_PART_LABELS = {
    "LENGTH": f"길이 {HOOK_MIN_SYL}~{HOOK_MAX_SYL}음절",
    "SPECIFIC": "구체적인 숫자·수량",
    "ADDRESS": "시청자에게 묻는 존댓말 질문",
    "STAKES": "손해·불편 단어",
    "CURIOSITY": "궁금증(물음표·이유·방법)",
}


def _hints(draft: ReelDraft, cfg: Config) -> list[str]:
    """Concrete numbers the model can act on: syllable counts and missing hook parts."""
    spm = cfg.syllables_per_minute
    hook_max = int(3 * spm / 60)
    beat_max = int(4 * spm / 60)
    hints: list[str] = []
    if 0 <= draft.chosen < len(draft.hooks):
        hook = draft.hooks[draft.chosen].spoken
        score, parts = score_hook(hook)
        missing = [_PART_LABELS[k] for k, v in parts.items() if v < 1]
        if score < cfg.hook_pass and missing:
            hints.append(f"훅 '{hook}'에 빠진 요소: {', '.join(missing)}")
        if speak_seconds(hook, spm) > 3:
            hints.append(f"훅 '{hook}'는 {syllables(hook)}음절입니다. {hook_max}음절 이하로 줄이세요")
    for i, b in enumerate(draft.beats[1:], start=2):
        if speak_seconds(b.spoken, spm) > 4:
            hints.append(
                f"{i}번째 비트 '{b.spoken}'는 {syllables(b.spoken)}음절입니다. "
                f"{beat_max}음절 이하로 줄이거나 두 비트로 나누세요"
            )
    return hints


def align_first_beat(draft: ReelDraft) -> ReelDraft:
    """beats[0] is the chosen hook by contract; copy it so a wording drift never fails the gate."""
    if not (0 <= draft.chosen < len(draft.hooks)) or not draft.beats:
        return draft
    hook = draft.hooks[draft.chosen]
    beats = [Beat(spoken=hook.spoken, on_screen=hook.on_screen), *draft.beats[1:]]
    return draft.model_copy(update={"beats": beats})


def draft_reel(
    client, cfg: Config, app: AppProfile, slot: PlanSlot, feedback: list[str],
    previous: ReelDraft | None = None,
) -> ReelDraft:
    resp = client.beta.messages.parse(
        model=cfg.model,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium"},
        cache_control={"type": "ephemeral"},
        system=build_system_prompt(cfg),
        messages=[{"role": "user", "content": _build_user_message(app, slot, feedback, previous)}],
        output_format=ReelDraft,
    )
    if resp.stop_reason == "refusal":
        raise ScriptRefused(resp.stop_details)
    if resp.parsed_output is None:
        raise ScriptUnreadable(resp.stop_reason)
    return resp.parsed_output


def _refusal_category(details) -> str:
    cat = getattr(details, "category", None)
    return str(cat if cat is not None else details)


def write_reel(
    client, cfg: Config, app: AppProfile, slot: PlanSlot
) -> tuple[ReelDraft | None, GateResult, int]:
    feedback: list[str] = []
    result = GateResult(passed=False, hook_score=0.0, total_seconds=0.0, reasons=[])
    attempts = 0
    previous: ReelDraft | None = None
    for _ in range(cfg.max_attempts):
        attempts += 1
        try:
            draft = draft_reel(client, cfg, app, slot, feedback, previous)
        except ScriptRefused as e:
            reason = f"모델이 거절했습니다: {_refusal_category(e.args[0] if e.args else '')}"
            result = GateResult(passed=False, hook_score=0.0, total_seconds=0.0, reasons=[reason])
            feedback = list(result.reasons)
            continue
        except ScriptUnreadable as e:
            reason = f"모델 응답을 읽지 못했습니다: {e.args[0] if e.args else ''}"
            result = GateResult(passed=False, hook_score=0.0, total_seconds=0.0, reasons=[reason])
            feedback = list(result.reasons)
            continue
        draft = align_first_beat(normalize_draft(draft))
        result = run_gate(draft, app, cfg)
        if result.passed:
            return draft, result, attempts
        feedback = list(result.reasons) + _hints(draft, cfg)
        previous = draft
    if previous is not None:
        result = result.model_copy(update={"last_draft": previous})
    return None, result, attempts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent.scriptwriter")
    ap.add_argument("--app", required=True)
    ap.add_argument("--dry", action="store_true", help="write one script to runs/manual/ only")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--apps-dir", default="apps")
    args = ap.parse_args(argv)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY가 설정되어 있지 않습니다. 키를 설정한 뒤 다시 실행하세요.", file=sys.stderr)
        return 2
    import anthropic

    cfg = load_config(Path(args.config)) if Path(args.config).exists() else Config()
    apps = load_apps(Path(args.apps_dir))
    if args.app not in apps:
        print(f"알 수 없는 앱: {args.app} (가능: {', '.join(sorted(apps))})", file=sys.stderr)
        return 2
    app = apps[args.app]
    slot = PlanSlot(
        week="manual", index=0, day="mon", app_id=app.id, problem=app.problems[0],
        scenario_id=app.scenarios[0].id if app.scenarios else "",
        hook_formula_hint="질문형",
    )
    draft, gate, attempts = write_reel(anthropic.Anthropic(), cfg, app, slot)
    out_dir = Path(cfg.runs_dir) / "manual"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{app.id}-draft.json"
    payload = {"attempts": attempts, "gate": gate.model_dump(), "draft": draft.model_dump() if draft else None}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out}\npassed={gate.passed} hook={gate.hook_score:.0f} seconds={gate.total_seconds:.1f} attempts={attempts}")
    for r in gate.reasons:
        print(f"- {r}")
    return 0 if gate.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
