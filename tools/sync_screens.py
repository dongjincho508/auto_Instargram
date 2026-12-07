"""Copy each app's store screenshots and icon into assets/screens/<app>/ (needs `gh`)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def gh(*args: str) -> bytes:
    return subprocess.run(["gh", "api", *args], check=True, capture_output=True).stdout


def sync(app: str, spec: dict) -> list[str]:
    repo = spec["repo"]
    dest = ROOT / "assets" / "screens" / app
    dest.mkdir(parents=True, exist_ok=True)
    listing = json.loads(gh(f"repos/{repo}/contents/{spec['dir']}"))
    pattern = re.compile(spec.get("only", r".+\.(png|jpe?g)$"), re.I)
    names = sorted(e["name"] for e in listing if e["type"] == "file" and pattern.fullmatch(e["name"]))
    raw = ["-H", "Accept: application/vnd.github.raw"]
    for name in names:
        (dest / name).write_bytes(gh(f"repos/{repo}/contents/{spec['dir']}/{name}", *raw))
    (dest / "icon.png").write_bytes(gh(f"repos/{repo}/contents/{spec['icon']}", *raw))
    return names


def main(argv: list[str]) -> int:
    manifest = yaml.safe_load((ROOT / "tools" / "screens_manifest.yaml").read_text(encoding="utf-8"))
    for app, spec in manifest.items():
        if argv and app not in argv:
            continue
        print(app, sync(app, spec))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
