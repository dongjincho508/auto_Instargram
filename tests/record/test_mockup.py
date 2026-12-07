from PIL import Image

from agent.record.mockup import mockup_video
from tests.conftest import probe


def make_pngs(d, n):
    d = d / "imgs"
    d.mkdir()
    for i in range(n):
        Image.new("RGB", (1080, 1920), (40 * i, 80, 120)).save(d / f"{i}.png")
    return d


def test_mockup_video_length(tmp_path):
    out = mockup_video(make_pngs(tmp_path, 3), 9.0, tmp_path / "m.mp4")
    info = probe(out)
    assert abs(info["duration"] - 9.0) < 0.2
    assert info["width"] == 1080 and info["height"] == 1920
