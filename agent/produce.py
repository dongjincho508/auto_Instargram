"""Weekly production orchestrator: plan -> script -> voice -> record -> compose."""
import argparse
import inspect
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agent.compose import TAIL, build_ass, compose_reel, fit_video, probe
from agent.images import ImageGen, ImagenGen
from agent.record.screens import caption_layout, screens_video
from agent.config import Config, load_apps, load_config
from agent.models import AppProfile, PlanSlot, Scenario, SlotResult
from agent.planner import plan_week
from agent.scriptwriter import write_reel
from agent.voice import GoogleTTS, TTSEngine, synthesize_beats


@dataclass
class Deps:
    client: object
    tts: TTSEngine
    recorders: dict[str, Callable] = field(default_factory=dict)
    apk_token: str = ""
    # AI scene photos; None = no image API, scene beats fall back to their screenshot.
    images: ImageGen | None = None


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

    images = None
    try:
        images = ImagenGen(cfg.image_model, cfg.image_location)
    except Exception as e:  # noqa: BLE001 - no credentials or library: run without AI photos
        print(f"AI 이미지 생성을 쓸 수 없어 스크린샷으로 대신합니다: {e}", file=sys.stderr)

    return Deps(client=anthropic.Anthropic(), tts=GoogleTTS(cfg.tts_voice, cfg.tts_speaking_rate),
                recorders={"web": web, "android": android, "mockup": mockup}, apk_token=token,
                images=images)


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
    except Exception as e:  # noqa: BLE001 - slot isolation
        raise StageError(f"{name} 실패: {e}") from e


def _make_slot(cfg: Config, app: AppProfile, slot: PlanSlot, d: Path, deps: Deps) -> tuple[SlotResult, dict]:
    info: dict = {}
    attempts = 0
    try:
        scenario = next((s for s in app.scenarios if s.id == slot.scenario_id), None)
        if scenario is None:
            raise StageError(f"시나리오 없음: {slot.scenario_id}")
        draft, gate, attempts = _stage("대본 작성", lambda: write_reel(deps.client, cfg, app, slot))
        info = {"gate": gate.model_dump(exclude={"last_draft"}), "attempts": attempts}
        if draft is None:
            last = gate.last_draft.model_dump() if gate.last_draft else None
            info["hook"] = _hook_text(last)
            _write_json(d / "reel.json", {"draft": None, "last_draft": last, **info})
            return SlotResult(slot=slot, status="failed", attempts=attempts,
                              reason="대본 작성 실패: " + "; ".join(gate.reasons)), info
        _write_json(d / "reel.json", {"draft": draft.model_dump(), **info})
        voice, starts = _stage("음성 합성", lambda: synthesize_beats(deps.tts, draft.beats, d))
        total = _stage("음성 합성", lambda: starts[-1] + _last_len(voice, starts))
        seconds = round(total + TAIL, 1)
        hook_seconds = round(starts[1], 1) if len(starts) > 1 else seconds
        info["seconds"] = seconds
        info["hook_seconds"] = hook_seconds
        if not cfg.min_seconds <= total + TAIL <= cfg.max_seconds:
            raise StageError(f"음성 길이 {seconds:.1f}초가 {cfg.min_seconds}~{cfg.max_seconds}초 범위를 벗어납니다")
        raw = d / "raw" / "raw.mp4"
        raw.parent.mkdir(exist_ok=True)
        layout = None
        notes: list[str] = []
        if scenario.kind == "screens":
            scenes = _make_scenes(deps.images, draft.beats, cfg.max_scene_images, d / "scenes", notes)
            raw = _stage("화면 구성", lambda: screens_video(
                scenario, app.name, draft.beats, starts, total + TAIL, raw, scenes))
            layout = caption_layout(draft.beats)
        else:
            raw = _stage("녹화", lambda: _record(deps.recorders[scenario.kind], scenario, raw, total + TAIL))

        def compose():
            fitted = fit_video(raw, total + 0.3, d / "fitted.mp4")
            ass = d / "subs.ass"
            ass.write_text(build_ass(draft.beats, starts, total, layout=layout), encoding="utf-8")
            music = Path("assets/music") / f"{app.music_mood}.mp3"
            final = compose_reel(fitted, voice, music, ass, d / "final.mp4")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.0", "-i", str(final),
                            "-frames:v", "1", "-q:v", "2", str(d / "cover.jpg")],
                           check=True, capture_output=True)

        _stage("합성", compose)
        return SlotResult(slot=slot, status="done", attempts=attempts, reason="; ".join(notes),
                          seconds=info.get("seconds"), hook_seconds=info.get("hook_seconds")), info
    except StageError as e:
        return SlotResult(slot=slot, status="failed", attempts=attempts, reason=str(e),
                          seconds=info.get("seconds"), hook_seconds=info.get("hook_seconds")), info
    except Exception as e:  # noqa: BLE001
        return SlotResult(slot=slot, status="failed", attempts=attempts, reason=f"제작 실패: {e}",
                          seconds=info.get("seconds"), hook_seconds=info.get("hook_seconds")), info


def _make_scenes(images: ImageGen | None, beats, limit: int, out_dir: Path, notes: list[str]) -> dict[int, Path]:
    """Generate the scene photos; a failure only drops that photo (the beat shows its screenshot)."""
    wanted = [(i, b.scene) for i, b in enumerate(beats) if b.scene][:limit]
    if not wanted:
        return {}
    if images is None:
        notes.append(f"AI 이미지 {len(wanted)}장을 만들 수 없어 스크린샷으로 대신했습니다")
        return {}
    scenes: dict[int, Path] = {}
    for i, prompt in wanted:
        target = out_dir / f"{i:02d}.png"
        if target.exists():  # re-run of the same slot: keep the photo already paid for
            scenes[i] = target
            continue
        try:
            scenes[i] = images.generate(prompt, target)
        except Exception as e:  # noqa: BLE001
            notes.append(f"{i + 1}번째 비트 AI 이미지 실패, 스크린샷으로 대신함: {e}")
    return scenes


def _record(recorder, scenario: Scenario, out: Path, seconds: float) -> Path:
    """Slideshow recorders take the voice length; screen recorders ignore it."""
    if "seconds" in inspect.signature(recorder).parameters:
        return recorder(scenario, out, seconds=seconds)
    return recorder(scenario, out)


def _last_len(voice: Path, starts: list[float]) -> float:
    return probe(voice)["duration"] - starts[-1]


def _clean_reason(reason: str, limit: int = 200) -> str:
    text = " ".join(reason.split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _summary(week: str, results: list[SlotResult], infos: dict[int, dict]) -> str:
    rows = ["| 슬롯 | 앱 | 형식 | 훅 | 훅 점수 | 훅 길이(초) | 길이(초) | 상태 | 사유·참고 |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        i = infos.get(r.slot.index, {})
        g = i.get("gate", {})
        hook = " ".join(str(i.get("hook", "")).split()).replace("|", "/")
        score = f"{g['hook_score']:.0f}" if "hook_score" in g else "-"
        secs = r.seconds if r.seconds is not None else i.get("seconds", "-")
        hook_secs = r.hook_seconds if r.hook_seconds is not None else "-"
        rows.append(f"| {r.slot.index} {r.slot.day} | {r.slot.app_id} | {r.slot.format} | {hook} | {score} | {hook_secs} "
                    f"| {secs} | {r.status} | {_clean_reason(r.reason)} |")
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

    results: list[SlotResult] = []
    infos: dict[int, dict] = {}
    for slot in plan:
        d = wk / f"{slot.index}-{slot.app_id}"
        d.mkdir(parents=True, exist_ok=True)
        _write_json(d / "slot.json", slot.model_dump())
        status_f = d / "status.json"
        reel_f = d / "reel.json"
        if status_f.exists():
            prev = SlotResult(**json.loads(status_f.read_text(encoding="utf-8")))
            if prev.status == "done":
                results.append(prev)
                infos[slot.index] = _load_info(reel_f)
                if prev.seconds is not None:
                    infos[slot.index]["seconds"] = prev.seconds
                continue
        reel_f.unlink(missing_ok=True)  # drop stale draft from an earlier attempt
        if slot.app_id not in apps:
            res, info = SlotResult(slot=slot, status="failed",
                                   reason=f"앱 정보 없음: {slot.app_id}"), {}
        else:
            res, info = _make_slot(cfg, apps[slot.app_id], slot, d, deps)
        _write_json(status_f, res.model_dump())
        for k, v in _load_info(reel_f).items():
            info.setdefault(k, v)
        results.append(res)
        infos[slot.index] = info
    (wk / "summary.md").write_text(_summary(week, results, infos), encoding="utf-8")
    return results


def _hook_text(draft: dict | None) -> str:
    if not draft or not 0 <= draft.get("chosen", -1) < len(draft.get("hooks", [])):
        return ""
    return draft["hooks"][draft["chosen"]]["on_screen"]


def _load_info(reel_f: Path) -> dict:
    if not reel_f.exists():
        return {}
    data = json.loads(reel_f.read_text(encoding="utf-8"))
    info = {"gate": data.get("gate", {}), "attempts": data.get("attempts", 0)}
    if not data.get("draft") and data.get("last_draft"):
        info["hook"] = _hook_text(data["last_draft"])
    d = data.get("draft")
    if d:
        info["hook"] = d["hooks"][d["chosen"]]["on_screen"]
        info["seconds"] = data.get("gate", {}).get("total_seconds", "-")
    return info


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
