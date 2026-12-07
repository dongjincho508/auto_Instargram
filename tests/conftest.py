import json
import subprocess
from pathlib import Path


def probe(path: Path) -> dict:
    """Temporary ffprobe helper; Task 9 replaces it with agent.compose.probe."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,codec_name,r_frame_rate:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    d = json.loads(out)
    s = d["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"width": s["width"], "height": s["height"], "codec": s["codec_name"],
            "fps": float(num) / float(den), "duration": float(d["format"]["duration"])}
