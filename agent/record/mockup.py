import subprocess
from pathlib import Path

W, H, FPS = 1080, 1920, 30
MAX_ZOOM = 1.06  # gentle: baked-in headline text must stay inside the frame


def mockup_video(images_dir: Path, seconds: float, out: Path) -> Path:
    images = sorted(p for p in Path(images_dir).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if not images:
        raise ValueError(f"no images in {images_dir}")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    per = seconds / len(images)
    frames = max(1, round(per * FPS))
    step = (MAX_ZOOM - 1) / frames
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in images:
        cmd += ["-i", str(p)]  # single frame; zoompan expands it
    chains = []
    for i in range(len(images)):
        chains.append(
            f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
            f"scale={W * 2}:{H * 2},"
            f"zoompan=z='min(1+{step:.6f}*on,{MAX_ZOOM})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={W}x{H}:fps={FPS}[v{i}]")
    concat = "".join(f"[v{i}]" for i in range(len(images))) + f"concat=n={len(images)}:v=1:a=0,format=yuv420p[v]"
    cmd += ["-filter_complex", ";".join(chains + [concat]), "-map", "[v]",
            "-c:v", "libx264", "-r", str(FPS), "-pix_fmt", "yuv420p", str(out)]
    subprocess.run(cmd, check=True)
    return out
