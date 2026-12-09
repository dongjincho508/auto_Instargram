"""Weekly production orchestrator: plan -> idea -> storyboard -> voice -> motion render -> caption."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agent.compose import TAIL, mux_reel, probe
from agent.config import Config, load_apps, load_config
from agent.ideas import pick_idea, recent_titles
from agent.models import AppProfile, IdeaBrief, PlanSlot, Scenario, SlotResult, Storyboard
from agent.planner import plan_week
from agent.render.motion import Overflow, render_carousel, render_reel
from agent.storyboard import write_storyboard
from agent.voice import GoogleTTS, TTSEngine, synthesize_beats

CAPTION_LINT = Path(".claude/skills/ig-caption/caption.py")
DOWNGRADE_NOTE = "뉴스 출처 없음 → list로 대체"


@dataclass
class Deps:
    client: object
    tts: TTSEngine
    # Live recorders (web/android/mockup). Every app now uses store screens through the motion renderer;
    # these stay available for scenarios of those kinds.
    recorders: dict[str, Callable] = field(default_factory=dict)
    apk_token: str = ""


def default_deps(cfg: Config) -> Deps:
    import anthropic

    from agent.record.android import record_android
    from agent.record.apk import fetch_apk
    from agent.record.mockup import mockup_video
    from agent.record.web import record_web

    token = os.environ.get("APP_REPOS_TOKEN", "")
    apk_dir = Path(cfg.runs_dir) / "apks"

    def web(sc: Scenario, out: Path, seconds: float | None = None) -> Path:
        return record_web(Path(sc.file), out, seconds=seconds)

    def android(sc: Scenario, out: Path) -> Path:
        apk = fetch_apk(sc.apk, apk_dir, token)
        return record_android(apk, Path(sc.file), out, [Path(f) for f in sc.fixtures])

    def mockup(sc: Scenario, out: Path, seconds: float | None = None) -> Path:
        return mockup_video(Path(sc.file), seconds or 45.0, out)

    return Deps(client=anthropic.Anthropic(), tts=GoogleTTS(cfg.tts_voice, cfg.tts_speaking_rate),
                recorders={"web": web, "android": android, "mockup": mockup}, apk_token=token)


class StageError(Exception):
    pass


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _history(runs: Path, week: str) -> list[PlanSlot]:
    out: list[PlanSlot] = []
    for d in sorted(p for p in runs.glob("*-W*") if p.is_dir() and p.name < week):
        f = d / "plan.json"
        if f.exists():
            out += [PlanSlot(**s) for s in json.loads(f.read_text(encoding="utf-8"))]
    return out


def _stage(name: str, fn):
    try:
        return fn()
    except StageError:
        raise
    except Exception as e:  # noqa: BLE001 - slot isolation
        raise StageError(f"{name} 실패: {e}") from e


def _overflow_feedback(e: Overflow) -> list[str]:
    out = []
    for i in e.items:
        if i["field"] == "scene":
            out.append(f"{i['scene'] + 1}번째 장면 내용이 화면에 다 들어가지 않습니다. "
                       "말풍선·표 행 수나 글자 수를 줄이세요")
        else:
            out.append(f"{i['scene'] + 1}번째 장면의 {i['field']} 글자가 화면 칸을 넘칩니다. 더 짧게 줄이세요")
    return out


def _caption_text(sb: Storyboard) -> str:
    return sb.caption.strip() + "\n\n" + " ".join(sb.hashtags) + "\n"


def _lint_caption(path: Path) -> list[str]:
    """FAIL lines from the ig-caption linter; a missing or broken linter is a note, not a failure."""
    if not CAPTION_LINT.exists():
        return ["캡션 검사기를 찾을 수 없습니다"]
    r = subprocess.run([sys.executable, str(CAPTION_LINT), str(path), "--json"], capture_output=True, text=True)
    try:
        checks = json.loads(r.stdout).get("checks", [])
    except json.JSONDecodeError:
        return [f"캡션 검사 실행 실패: {r.stderr.strip()[-200:]}"]
    return [f"캡션 {c['check']}: {c.get('detail', '')}" for c in checks if c.get("status") == "FAIL"]


def _render(cfg: Config, app: AppProfile, slot: PlanSlot, brief: IdeaBrief, sb: Storyboard, d: Path,
            deps: Deps) -> tuple[Storyboard, Path, list[float], float, int]:
    """Voice + carousel + reel; one storyboard rewrite when text overflows. Returns what was rendered."""
    for attempt in range(2):
        voice, starts = _stage("음성 합성", lambda: synthesize_beats(deps.tts, sb.scenes, d))
        total = probe(voice)["duration"]
        try:
            slides = 0
            shutil.rmtree(d / "carousel", ignore_errors=True)  # no slides left over from an earlier draft
            if brief.pillar != "relate":
                slides = len(render_carousel(sb, app, d / "carousel"))
            render_reel(sb, app, starts, total + TAIL, d / "motion.mp4")
            return sb, voice, starts, total, slides
        except Overflow as e:
            if attempt == 1:
                raise StageError("렌더 실패: 글자가 화면을 넘칩니다 - " + "; ".join(_overflow_feedback(e)))
            new, reasons, _ = _stage("대본 수정", lambda: write_storyboard(
                deps.client, cfg, app, slot, brief, feedback=_overflow_feedback(e), previous=sb))
            if new is None:
                raise StageError("대본 수정 실패: " + "; ".join(reasons))
            sb = new
            _write_json(d / "storyboard.json", sb.model_dump(mode="json"))
        except Exception as e:  # noqa: BLE001
            raise StageError(f"렌더 실패: {e}") from e
    raise AssertionError("unreachable")


def _make_slot(cfg: Config, app: AppProfile, slot: PlanSlot, d: Path, deps: Deps,
               recent: list[str]) -> SlotResult:
    res = SlotResult(slot=slot, status="failed", pillar=slot.pillar)
    notes: list[str] = []
    try:
        brief = _stage("아이디어", lambda: pick_idea(deps.client, cfg, app, slot, recent))
        if brief is None:
            raise StageError("아이디어 실패: 기준을 넘은 후보가 없습니다")
        _write_json(d / "idea.json", brief.model_dump(mode="json"))
        res.pillar, res.idea_title = brief.pillar, brief.idea.title
        res.idea_score, res.sources = brief.idea.total, len(brief.sources)
        if brief.downgraded:
            notes.append(DOWNGRADE_NOTE)

        sb, reasons, attempts = _stage("대본 작성", lambda: write_storyboard(deps.client, cfg, app, slot, brief))
        res.attempts = attempts
        if sb is None:
            raise StageError("대본 작성 실패: " + "; ".join(reasons))
        _write_json(d / "storyboard.json", sb.model_dump(mode="json"))

        sb, voice, starts, total, res.slides = _render(cfg, app, slot, brief, sb, d, deps)
        res.seconds = round(total + TAIL, 1)
        res.hook_seconds = round(starts[1], 1) if len(starts) > 1 else res.seconds

        def compose():
            music = Path("assets/music") / f"{app.music_mood}.mp3"
            final = mux_reel(d / "motion.mp4", voice, music, d / "final.mp4")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.0", "-i", str(final),
                            "-frames:v", "1", "-q:v", "2", str(d / "cover.jpg")],
                           check=True, capture_output=True)

        _stage("합성", compose)
        caption = d / "caption.txt"
        caption.write_text(_caption_text(sb), encoding="utf-8")
        notes += _lint_caption(caption)
        res.status = "done"
    except StageError as e:
        notes.insert(0, str(e))
    except Exception as e:  # noqa: BLE001
        notes.insert(0, f"제작 실패: {e}")
    res.reason = "; ".join(notes)
    return res


def _clean_reason(reason: str, limit: int = 200) -> str:
    text = " ".join(reason.split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "/")


def _summary(week: str, results: list[SlotResult]) -> str:
    rows = ["| 슬롯 | 기둥 | 앱 | 아이디어 제목 | 심사 점수 | 출처 수 | 릴스 길이 | 카드 장수 | 상태 | 사유·참고 |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        score = r.idea_score if r.idea_score is not None else "-"
        secs = r.seconds if r.seconds is not None else "-"
        rows.append(f"| {r.slot.index} {r.slot.day} | {r.pillar or r.slot.pillar} | {r.slot.app_id} "
                    f"| {_cell(r.idea_title) or '-'} | {score} | {r.sources} | {secs} | {r.slides} "
                    f"| {r.status} | {_clean_reason(r.reason)} |")
    return f"# {week} 제작 결과\n\n" + "\n".join(rows) + "\n"


def produce_week(cfg: Config, week: str, deps: Deps, only_apps: list[str] | None = None,
                 apps: dict[str, AppProfile] | None = None) -> list[SlotResult]:
    apps = apps if apps is not None else load_apps(Path("apps"))
    runs = Path(cfg.runs_dir)
    wk = runs / week
    wk.mkdir(parents=True, exist_ok=True)
    plan_file = wk / "plan.json"
    if plan_file.exists():
        plan = [PlanSlot(**s) for s in json.loads(plan_file.read_text(encoding="utf-8"))]
    else:
        plan = plan_week(apps, cfg, week, _history(runs, week), only_apps)
        if plan:  # never persist an empty plan: it would block re-planning
            _write_json(plan_file, [s.model_dump() for s in plan])
    if only_apps:
        planned = {s.app_id for s in plan}
        missing = [a for a in only_apps if a not in planned]
        if plan_file.exists() and missing:
            print(f"경고: 저장된 계획({plan_file})에 없는 앱이 있습니다: {', '.join(missing)}. "
                  f"저장된 계획을 그대로 사용합니다. 다시 계획하려면 {plan_file}을 삭제하세요.",
                  file=sys.stderr)

    recent = recent_titles(runs, week)
    results: list[SlotResult] = []
    for slot in plan:
        d = wk / f"{slot.index}-{slot.app_id}"
        d.mkdir(parents=True, exist_ok=True)
        _write_json(d / "slot.json", slot.model_dump())
        status_f = d / "status.json"
        if status_f.exists():
            prev = SlotResult(**json.loads(status_f.read_text(encoding="utf-8")))
            if prev.status == "done":
                results.append(prev)
                continue
        if slot.app_id not in apps:
            res = SlotResult(slot=slot, status="failed", pillar=slot.pillar, reason=f"앱 정보 없음: {slot.app_id}")
        else:
            res = _make_slot(cfg, apps[slot.app_id], slot, d, deps, recent)
        _write_json(status_f, res.model_dump())
        if res.idea_title:
            recent.append(res.idea_title)
        results.append(res)
    (wk / "summary.md").write_text(_summary(week, results), encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent.produce")
    ap.add_argument("--week", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args(argv)
    cfg_path = Path(args.config).resolve()
    os.chdir(cfg_path.parent)
    cfg = load_config(cfg_path)
    only = [a for a in args.only.split(",") if a] or None
    apps = load_apps(Path("apps"))
    if only:
        unknown = [a for a in only if a not in apps]
        if unknown:
            print(f"알 수 없는 앱: {', '.join(unknown)} (가능: {', '.join(sorted(apps))})", file=sys.stderr)
            return 2
    results = produce_week(cfg, args.week, default_deps(cfg), only, apps=apps)
    print((Path(cfg.runs_dir) / args.week / "summary.md").read_text(encoding="utf-8"))
    return 1 if not results or all(r.status == "failed" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
