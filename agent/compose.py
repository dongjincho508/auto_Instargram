import json
import subprocess
from pathlib import Path

from agent.models import Beat

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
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


def _ts(t: float) -> str:
    cs = round(t * 100)
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _esc(text: str) -> str:
    # ASS override/escape characters -> look-alike full-width glyphs; newlines -> \N
    text = text.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
    return text.replace("\r", "").replace("\n", "\\N")


def build_ass(beats: list[Beat], starts: list[float], total: float, font: str = "Pretendard",
              layout: list[tuple[int, int, int, int]] | None = None) -> str:
    """`layout` optionally gives (alignment, x, y, font size) per beat; default is one centered spot."""
    margin_l, margin_r, y = 120, 230, 1150
    cx = margin_l + (W - margin_l - margin_r) // 2  # 485
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
        f"-1,0,0,0,100,100,0,0,1,6,0,5,{margin_l},{margin_r},0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    for i, beat in enumerate(beats):
        end = starts[i + 1] if i + 1 < len(beats) else total
        an, x, yy, size = layout[i] if layout else (5, cx, y, 0)
        tags = f"\\an{an}\\pos({x},{yy})" + (f"\\fs{size}" if size else "")
        lines.append(f"Dialogue: 0,{_ts(starts[i])},{_ts(end)},Default,,0,0,0,,"
                     f"{{{tags}}}{_esc(beat.on_screen)}")
    return head + "\n".join(lines) + "\n"


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-1500:]}")


def _filter_path(p: Path) -> str:
    s = str(Path(p).resolve())
    for ch in ("\\", ":", "'", ",", "[", "]", ";"):
        s = s.replace(ch, "\\" + ch)
    return s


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


def compose_reel(video: Path, voice: Path, music: Path, ass: Path, out: Path) -> Path:
    total = probe(voice)["duration"] + TAIL
    fade_at = max(total - 1.0, 0)
    graph = (
        f"[0:v]tpad=stop_mode=clone:stop_duration={TAIL},"
        f"ass='{_filter_path(ass)}':fontsdir='{_filter_path(FONTS_DIR)}',"
        f"trim=duration={total:.3f},setpts=PTS-STARTPTS,format=yuv420p[v];"
        f"[1:a]aresample=44100,apad=pad_dur={TAIL},atrim=duration={total:.3f},volume=0dB[vo];"
        f"[2:a]aresample=44100,atrim=duration={total:.3f},volume=-20dB,"
        f"afade=t=out:st={fade_at:.3f}:d=1[mu];"
        f"[vo][mu]amix=inputs=2:duration=longest:normalize=0,aformat=channel_layouts=stereo[a]"
    )
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(voice),
          "-stream_loop", "-1", "-i", str(music),
          "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
          "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)])
    return Path(out)
