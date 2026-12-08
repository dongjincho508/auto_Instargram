import datetime
import json
from pathlib import Path

from agent.config import Config
from agent.models import AppProfile, PlanSlot


def _prev_week(week: str) -> str:
    y, w = week.split("-W")
    d = datetime.date.fromisocalendar(int(y), int(w), 1) - datetime.timedelta(days=7)
    iy, iw, _ = d.isocalendar()
    return f"{iy}-W{iw:02d}"


def _formula_ids(cfg: Config) -> list[str]:
    path = Path(cfg.skills_dir) / "ig-reel" / "hooks.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    hooks = data["hooks"]
    if isinstance(hooks, dict):
        return [str(h.get("id", k)) if isinstance(h, dict) else str(k) for k, h in hooks.items()]
    return [str(h.get("id", h.get("name"))) for h in hooks]


def _lru(options: list[str], used: list[str]) -> str:
    """Least recently used option; never-used ranks oldest; ties keep list order."""
    last = {o: -1 for o in options}
    for i, u in enumerate(used):
        if u in last:
            last[u] = i
    return min(options, key=lambda o: last[o])


def _pick_format(cfg: Config, app: AppProfile, mine: list[PlanSlot], seq: list[PlanSlot]) -> str:
    """Least recently used format for this app; ties go to the one used least recently overall.

    Formats other than demo need store screenshots (a 'screens' scenario).
    """
    formats = list(cfg.formats) or ["demo"]
    if not any(sc.kind == "screens" for sc in app.scenarios):
        return "demo"
    mine_last = {f: -1 for f in formats}
    all_last = {f: -1 for f in formats}
    for k, s in enumerate(mine):
        if s.format in mine_last:
            mine_last[s.format] = k
    for k, s in enumerate(seq):
        if s.format in all_last:
            all_last[s.format] = k
    return min(formats, key=lambda f: (mine_last[f], all_last[f], formats.index(f)))


def plan_week(
    apps: dict[str, AppProfile],
    cfg: Config,
    week: str,
    history: list[PlanSlot],
    only_apps: list[str] | None = None,
) -> list[PlanSlot]:
    candidates = {
        i: a for i, a in apps.items()
        if a.scenarios and (only_apps is None or i in only_apps)
    }
    formulas = _formula_ids(cfg)
    window = {week, _prev_week(week)}
    seq: list[PlanSlot] = list(history)
    chosen: list[PlanSlot] = []

    for index in range(cfg.slots_per_week):
        prev_app = seq[-1].app_id if seq else None
        allowed = []
        for i, a in candidates.items():
            if a.max_per_two_weeks is not None:
                n = sum(1 for s in seq if s.app_id == i and s.week in window)
                if n >= a.max_per_two_weeks:
                    continue
            allowed.append(i)
        if len(allowed) > 1:
            allowed = [i for i in allowed if i != prev_app]
        if not allowed:
            continue
        used_apps = [s.app_id for s in seq]
        last = {i: -1 for i in allowed}
        for k, u in enumerate(used_apps):
            if u in last:
                last[u] = k
        app_id = min(allowed, key=lambda i: (last[i], -candidates[i].weight, i))
        app = candidates[app_id]
        mine = [s for s in seq if s.app_id == app_id]
        problem = _lru(app.problems, [s.problem for s in mine]) if app.problems else ""
        scenario = _lru([sc.id for sc in app.scenarios], [s.scenario_id for s in mine])

        recent = {s.hook_formula_hint for s in seq[-4:]}
        start = 0
        if seq and seq[-1].hook_formula_hint in formulas:
            start = formulas.index(seq[-1].hook_formula_hint) + 1
        hint = formulas[start % len(formulas)]
        for k in range(len(formulas)):
            f = formulas[(start + k) % len(formulas)]
            if f not in recent:
                hint = f
                break

        fmt = _pick_format(cfg, app, mine, seq)

        slot = PlanSlot(week=week, index=index, day=cfg.days[index], app_id=app_id,
                        problem=problem, scenario_id=scenario, hook_formula_hint=hint, format=fmt)
        seq.append(slot)
        chosen.append(slot)
    return chosen
