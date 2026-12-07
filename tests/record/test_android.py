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
