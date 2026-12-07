import os
import subprocess
from pathlib import Path

from agent.models import ApkSource


def fetch_apk(src: ApkSource, dest: Path, token: str) -> Path:
    """Download a release asset with gh; skip when it is already present."""
    dest = Path(dest)
    target = dest / src.asset
    if target.exists():
        return target
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["gh", "release", "download", src.tag, "-R", src.repo, "-p", src.asset, "-D", str(dest)],
        check=True, env={**os.environ, "GH_TOKEN": token},
    )
    return target
