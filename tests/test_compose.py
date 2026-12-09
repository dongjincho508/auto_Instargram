import subprocess
from pathlib import Path

import pytest

from agent.compose import fit_video, mux_reel, probe

FONTS = Path(__file__).parent.parent / "assets" / "fonts"


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_color_video(d, seconds, w, h, name="raw.mp4"):
    out = d / name
    ff("-f", "lavfi", "-i", f"color=c=blue:s={w}x{h}:r=25:d={seconds}",
       "-pix_fmt", "yuv420p", str(out))
    return out


def make_sine(d, seconds, name="v.wav", freq=440):
    out = d / name
    ff("-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=24000:duration={seconds}", str(out))
    return out


def test_fit_video_extends_short_recording(tmp_path):
    out = fit_video(make_color_video(tmp_path, 4.0, 720, 1280), 10.0, tmp_path / "f.mp4")
    p = probe(out)
    assert (p["width"], p["height"]) == (1080, 1920) and abs(p["duration"] - 10.0) < 0.1
    assert round(p["fps"]) == 30 and p["acodec"] is None


def test_fit_video_trims_and_handles_wide(tmp_path):
    out = fit_video(make_color_video(tmp_path, 6.0, 1920, 1080), 3.0, tmp_path / "f.mp4")
    p = probe(out)
    assert (p["width"], p["height"]) == (1080, 1920) and abs(p["duration"] - 3.0) < 0.1


def test_mux_reel_has_audio_and_video(tmp_path):
    video = fit_video(make_color_video(tmp_path, 4.3, 720, 1280), 4.3, tmp_path / "f.mp4")
    voice = make_sine(tmp_path, 4.0)
    music = make_sine(tmp_path, 2.0, "m.wav", 220)
    p = probe(mux_reel(video, voice, music, tmp_path / "out.mp4"))
    assert p["vcodec"] == "h264" and p["acodec"] == "aac" and p["fps"] == 30
    assert (p["width"], p["height"]) == (1080, 1920)
    assert 4.2 < p["duration"] < 4.5
