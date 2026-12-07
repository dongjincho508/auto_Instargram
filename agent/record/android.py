import subprocess
import time
from pathlib import Path


def android_commands(apk: Path, flow: Path, remote: str = "/sdcard/rec.mp4",
                     out: Path | None = None) -> list[list[str]]:
    pull = ["adb", "pull", remote] + ([str(out)] if out else [])
    return [
        ["adb", "install", "-r", str(apk)],
        ["adb", "shell", "settings", "put", "system", "screen_off_timeout", "600000"],
        ["adb", "shell", "screenrecord", "--size", "1080x1920", "--bit-rate", "8000000",
         "--time-limit", "120", remote],
        ["maestro", "test", str(flow)],
        ["adb", "shell", "pkill", "-INT", "screenrecord"],
        pull,
    ]


def record_android(apk: Path, flow: Path, out: Path, fixtures: list[Path]) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for f in fixtures:
        subprocess.run(["adb", "push", str(f), "/sdcard/Pictures/"], check=True)
        subprocess.run(
            ["adb", "shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
             "-d", f"file:///sdcard/Pictures/{Path(f).name}"], check=True)
    recorder = None
    for cmd in android_commands(apk, flow, out=out):
        if cmd[:3] == ["adb", "shell", "screenrecord"]:
            recorder = subprocess.Popen(cmd)  # background
            time.sleep(1)
        elif cmd[:4] == ["adb", "shell", "pkill", "-INT"]:
            subprocess.run(cmd, check=False)
            if recorder:
                recorder.wait(timeout=30)
            time.sleep(1)  # let the mp4 finalize
        else:
            subprocess.run(cmd, check=True)
    return out
