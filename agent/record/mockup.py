import subprocess
from pathlib import Path

W, H, FPS = 1080, 1920, 30
MAX_ZOOM = 1.06  # gentle: baked-in headline text must stay inside the frame


def slideshow(images: list[Path], durations: list[float], out: Path, max_zoom: float = MAX_ZOOM) -> Path:
    """One still per segment, each slowly zooming in over its own duration; hard cuts between."""
    if not images or len(images) != len(durations):
        raise ValueError("need one duration per image")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in images:
        cmd += ["-i", str(p)]  # single frame; zoompan expands it
    chains = []
    for i, secs in enumerate(durations):
        frames = max(1, round(secs * FPS))
        step = (max_zoom - 1) / frames
        chains.append(
            f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
            f"scale={W * 2}:{H * 2},"
            f"zoompan=z='min(1+{step:.6f}*on,{max_zoom})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={W}x{H}:fps={FPS}[v{i}]")
    concat = "".join(f"[v{i}]" for i in range(len(images))) + f"concat=n={len(images)}:v=1:a=0,format=yuv420p[v]"
    cmd += ["-filter_complex", ";".join(chains + [concat]), "-map", "[v]",
            "-c:v", "libx264", "-r", str(FPS), "-pix_fmt", "yuv420p", str(out)]
    subprocess.run(cmd, check=True)
    return out


def mockup_video(images_dir: Path, seconds: float, out: Path) -> Path:
    images = sorted(p for p in Path(images_dir).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if not images:
        raise ValueError(f"no images in {images_dir}")
    return slideshow(images, [seconds / len(images)] * len(images), out)
