"""Claude scriptwriter: drafts a ReelDraft and retries until the quality gate passes."""
import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from agent.config import Config, load_apps, load_config
from agent.models import AppProfile, GateResult, PlanSlot, ReelDraft
from agent.quality.gate import normalize_draft, run_gate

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
            return sc.shows
    return "시나리오 없음"


def _build_user_message(app: AppProfile, slot: PlanSlot, feedback: list[str]) -> str:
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
    return msg


def draft_reel(client, cfg: Config, app: AppProfile, slot: PlanSlot, feedback: list[str]) -> ReelDraft:
    resp = client.beta.messages.parse(
        model=cfg.model,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium"},
        cache_control={"type": "ephemeral"},
        system=build_system_prompt(cfg),
        messages=[{"role": "user", "content": _build_user_message(app, slot, feedback)}],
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
    for _ in range(cfg.max_attempts):
        attempts += 1
        try:
            draft = draft_reel(client, cfg, app, slot, feedback)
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
        draft = normalize_draft(draft)
        result = run_gate(draft, app, cfg)
        if result.passed:
            return draft, result, attempts
        feedback = list(result.reasons)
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
