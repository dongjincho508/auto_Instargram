import json
import subprocess
from pathlib import Path

W, H, FPS = 1080, 1920, 30
TAIL = 0.3


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,r_frame_rate:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    d = json.loads(out)
    info = {"width": None, "height": None, "duration": float(d["format"]["duration"]),
            "fps": None, "vcodec": None, "acodec": None}
    for s in d["streams"]:
        if s["codec_type"] == "video" and info["vcodec"] is None:
            num, den = s["r_frame_rate"].split("/")
            info.update(width=s["width"], height=s["height"], vcodec=s["codec_name"],
                        fps=float(num) / float(den))
        elif s["codec_type"] == "audio" and info["acodec"] is None:
            info["acodec"] = s["codec_name"]
    return info


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-1500:]}")


def fit_video(raw: Path, seconds: float, out: Path) -> Path:
    info = probe(raw)
    if info["width"] > info["height"]:  # landscape: center crop to fill
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"fps={FPS},setsar=1")
        graph = f"[0:v]{vf},"
    else:  # fit inside, blurred copy as background
        graph = (f"[0:v]split[a][b];"
                 f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2[bg];"
                 f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={FPS},setsar=1,")
    graph += (f"tpad=stop_mode=clone:stop_duration={seconds:.3f},"
              f"trim=duration={seconds:.3f},setpts=PTS-STARTPTS,format=yuv420p[v]")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-filter_complex", graph,
          "-map", "[v]", "-an", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
          str(out)])
    return Path(out)


def mux_reel(video: Path, voice: Path, music: Path, out: Path) -> Path:
    """Rendered video + voice (0 dB) + music (-20 dB, 1 s fade at the end); as long as the voice plus TAIL."""
    total = probe(voice)["duration"] + TAIL
    fade_at = max(total - 1.0, 0)
    graph = (
        f"[0:v]tpad=stop_mode=clone:stop_duration={TAIL},"
        f"trim=duration={total:.3f},setpts=PTS-STARTPTS,format=yuv420p[v];"
        f"[1:a]aresample=44100,apad=pad_dur={TAIL},atrim=duration={total:.3f},volume=0dB[vo];"
        f"[2:a]aresample=44100,atrim=duration={total:.3f},volume=-20dB,"
        f"afade=t=out:st={fade_at:.3f}:d=1[mu];"
        f"[vo][mu]amix=inputs=2:duration=longest:normalize=0,aformat=channel_layouts=stereo[a]"
    )
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(voice),
          "-stream_loop", "-1", "-i", str(music),
          "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
          "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)])
    return Path(out)
