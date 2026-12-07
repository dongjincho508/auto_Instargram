from pathlib import Path

from PIL import Image

from agent.compose import probe
from agent.models import Beat, Scenario, Screen
from agent.record.screens import (CTA_CAPTION, FEATURE_CAPTION, HOOK_CAPTION, assign_screens,
                                  caption_layout, render_frames, roles, screens_video)


def beats(*screens):
    return [Beat(spoken=f"대사 {i}", on_screen=f"자막 {i}", screen=s) for i, s in enumerate(screens)]


def scenario(tmp_path, n=3):
    folder = tmp_path / "shots"
    folder.mkdir()
    colors = ["red", "green", "blue", "yellow"]
    for i in range(n):
        Image.new("RGB", (1080, 1920), colors[i]).save(folder / f"{i}.png")
    Image.new("RGB", (512, 512), "white").save(folder / "icon.png")
    return Scenario(id="s", kind="screens", file=str(folder), shows="x",
                    screens=[Screen(file=f"{i}.png", shows=f"화면 {i}") for i in range(n)])


def test_roles_hook_features_cta():
    assert roles(beats(None, 1, 2, None)) == ["hook", "feature", "feature", "cta"]
    assert roles(beats(None, 1)) == ["hook", "feature"]


def test_caption_layout_follows_roles():
    assert caption_layout(beats(None, 0, None)) == [HOOK_CAPTION, FEATURE_CAPTION, CTA_CAPTION]


def test_assign_screens_uses_choice_and_fills_gaps():
    picks = assign_screens(beats(None, 2, None, 99, None), 3)
    assert picks[1] == 2          # script's choice
    assert picks[2] == 0          # missing -> next screen after the last choice
    assert picks[3] == 1          # out of range -> next one
    assert picks[0] == picks[1]   # hook background = first feature screen
    assert picks[4] == picks[3]   # CTA background = last feature screen


def test_render_frames_full_size(tmp_path):
    frames = render_frames(scenario(tmp_path), "앱", beats(None, 1, 0, None), tmp_path / "f")
    assert [f.name for f in frames] == ["00-hook.png", "01-feature.png", "02-feature.png", "03-cta.png"]
    for f in frames:
        assert Image.open(f).size == (1080, 1920)
    # the feature card shows the chosen screen in the middle of the frame
    assert Image.open(frames[1]).getpixel((540, 700))[1] > 100   # green screen
    assert Image.open(frames[2]).getpixel((540, 700))[0] > 200   # red screen


def test_screens_video_cuts_on_beats(tmp_path):
    out = screens_video(scenario(tmp_path), "앱", beats(None, 0, 1, None), [0.0, 1.0, 2.0, 3.0], 4.0,
                        tmp_path / "v.mp4")
    info = probe(out)
    assert (info["width"], info["height"]) == (1080, 1920)
    assert abs(info["duration"] - 4.0) < 0.1
