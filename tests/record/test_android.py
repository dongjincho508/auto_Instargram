import subprocess
from pathlib import Path
from unittest.mock import patch

from agent.models import ApkSource
from agent.record.android import android_commands
from agent.record.apk import fetch_apk


def test_android_commands_order():
    cmds = android_commands(Path("a.apk"), Path("f.yaml"))
    assert cmds[0] == ["adb", "install", "-r", "a.apk"]
    assert cmds[1] == ["adb", "shell", "settings", "put", "system", "screen_off_timeout", "600000"]
    assert cmds[2][:4] == ["adb", "shell", "screenrecord", "--size"]
    assert "1080x1920" in cmds[2] and "8000000" in cmds[2] and cmds[2][-1] == "/sdcard/rec.mp4"
    assert cmds[3] == ["maestro", "test", "f.yaml"]
    assert cmds[4] == ["adb", "shell", "pkill", "-INT", "screenrecord"]
    assert cmds[5][:3] == ["adb", "pull", "/sdcard/rec.mp4"]


SRC = ApkSource(repo="o/r", tag="latest", asset="A.apk")


def test_fetch_apk_runs_gh(tmp_path):
    with patch("agent.record.apk.subprocess.run") as run:
        res = fetch_apk(SRC, tmp_path, "tok")
    cmd = run.call_args.args[0]
    assert cmd[:4] == ["gh", "release", "download", "latest"]
    assert ["-R", "o/r"] == cmd[4:6] and ["-p", "A.apk"] == cmd[6:8] and ["-D", str(tmp_path)] == cmd[8:10]
    assert run.call_args.kwargs["env"]["GH_TOKEN"] == "tok"
    assert res == tmp_path / "A.apk"


def test_fetch_apk_skips_existing(tmp_path):
    (tmp_path / "A.apk").write_bytes(b"x")
    with patch("agent.record.apk.subprocess.run") as run:
        res = fetch_apk(SRC, tmp_path, "tok")
    run.assert_not_called()
    assert res == tmp_path / "A.apk"


import pytest

from agent.record import android


def _run_factory(calls, fail_on=None, pull_out=None):
    def fake_run(cmd, **kw):
        calls.append(cmd)
        if fail_on and cmd[:2] == fail_on:
            raise subprocess.CalledProcessError(1, cmd)
        if cmd[:2] == ["adb", "pull"] and pull_out is not None:
            Path(cmd[-1]).write_bytes(pull_out)
        return None
    return fake_run


def test_maestro_failure_still_stops_recorder(tmp_path):
    calls = []
    with patch("agent.record.android.subprocess.run", _run_factory(calls, fail_on=["maestro", "test"])), \
         patch("agent.record.android.subprocess.Popen") as popen, \
         patch("agent.record.android.time.sleep"):
        with pytest.raises(subprocess.CalledProcessError):
            android.record_android(Path("a.apk"), Path("f.yaml"), tmp_path / "o.mp4", [])
    assert ["adb", "shell", "pkill", "-INT", "screenrecord"] in calls
    popen.return_value.wait.assert_called()


def test_truncated_recording_raises(tmp_path):
    calls = []
    times = iter([0.0, 130.0])
    with patch("agent.record.android.subprocess.run", _run_factory(calls, pull_out=b"x")), \
         patch("agent.record.android.subprocess.Popen"), \
         patch("agent.record.android.time.sleep"), \
         patch("agent.record.android.time.monotonic", lambda: next(times)):
        with pytest.raises(RuntimeError, match="truncated"):
            android.record_android(Path("a.apk"), Path("f.yaml"), tmp_path / "o.mp4", [])


def test_empty_pull_raises(tmp_path):
    calls = []
    times = iter([0.0, 5.0])
    with patch("agent.record.android.subprocess.run", _run_factory(calls, pull_out=b"")), \
         patch("agent.record.android.subprocess.Popen"), \
         patch("agent.record.android.time.sleep"), \
         patch("agent.record.android.time.monotonic", lambda: next(times)):
        with pytest.raises(RuntimeError, match="missing or empty"):
            android.record_android(Path("a.apk"), Path("f.yaml"), tmp_path / "o.mp4", [])


def test_success_returns_out(tmp_path):
    calls = []
    times = iter([0.0, 5.0])
    with patch("agent.record.android.subprocess.run", _run_factory(calls, pull_out=b"x")), \
         patch("agent.record.android.subprocess.Popen"), \
         patch("agent.record.android.time.sleep"), \
         patch("agent.record.android.time.monotonic", lambda: next(times)):
        assert android.record_android(Path("a.apk"), Path("f.yaml"), tmp_path / "o.mp4", []) == tmp_path / "o.mp4"


def test_fixtures_trigger_media_scan(tmp_path):
    calls = []
    times = iter([0.0, 5.0])
    with patch("agent.record.android.subprocess.run", _run_factory(calls, pull_out=b"x")), \
         patch("agent.record.android.subprocess.Popen"), \
         patch("agent.record.android.time.sleep"), \
         patch("agent.record.android.time.monotonic", lambda: next(times)):
        android.record_android(Path("a.apk"), Path("f.yaml"), tmp_path / "o.mp4", [Path("x/p.jpg")])
    scan = ["adb", "shell", "content", "call", "--method", "scan_volume",
            "--uri", "content://media", "--arg", "external_primary"]
    assert scan in calls
    assert any(c[:5] == ["adb", "shell", "am", "broadcast", "-a"] for c in calls)
    assert calls.index(["adb", "push", "x/p.jpg", "/sdcard/Pictures/"]) < calls.index(scan) < calls.index(
        ["adb", "install", "-r", "a.apk"])
