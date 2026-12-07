import subprocess
import time
from pathlib import Path

TIME_LIMIT_S = 120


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
    if fixtures:
        subprocess.run(
            ["adb", "shell", "content", "call", "--method", "scan_volume",
             "--uri", "content://media", "--arg", "external_primary"], check=True)
    recorder = None
    started = 0.0
    elapsed = 0.0
    try:
        for cmd in android_commands(apk, flow, out=out):
            if cmd[:3] == ["adb", "shell", "screenrecord"]:
                recorder = subprocess.Popen(cmd)  # background
                time.sleep(1)
                started = time.monotonic()
            elif cmd[:4] == ["adb", "shell", "pkill", "-INT"]:
                break  # handled in finally
            else:
                subprocess.run(cmd, check=True)
                if cmd[:2] == ["maestro", "test"]:
                    elapsed = time.monotonic() - started
    finally:
        _stop_recorder(recorder)
    if elapsed >= TIME_LIMIT_S:
        raise RuntimeError(f"flow took {elapsed:.0f}s, recording hit the {TIME_LIMIT_S}s limit and is truncated")
    subprocess.run(android_commands(apk, flow, out=out)[-1], check=True)
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"pulled recording missing or empty: {out}")
    return out


def _stop_recorder(recorder) -> None:
    subprocess.run(["adb", "shell", "pkill", "-INT", "screenrecord"], check=False)
    if recorder is not None:
        try:
            recorder.wait(timeout=30)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
    time.sleep(1)  # let the mp4 finalize
