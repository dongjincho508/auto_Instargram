from pathlib import Path

from agent.config import load_apps

ROOT = Path(__file__).resolve().parent.parent
IDS = {"dresscode", "dasion", "drugalert", "malbut", "pickit", "skyletter", "pointclock"}


def apps():
    return load_apps(ROOT / "apps")


def test_all_seven_apps_load():
    assert set(apps()) == IDS


def test_dasion_uses_only_screens_without_faces():
    allowed = {"03-chat.png", "05-ai-intro.png", "06-contacts.png", "07-welcome.png"}
    for s in apps()["dasion"].scenarios:
        assert s.kind in ("mockup", "screens")
        assert {x.file for x in s.screens} <= allowed
    on_disk = {p.name for p in (ROOT / "assets/screens/dasion").glob("*.png")} - {"icon.png"}
    assert on_disk <= allowed


def test_pointclock_capped():
    assert apps()["pointclock"].max_per_two_weeks == 1


def test_drugalert_bans_medical_claims():
    assert {"치료", "효과 보장", "완치"} <= set(apps()["drugalert"].banned_phrases)


def test_every_scenario_file_exists():
    for a in apps().values():
        for s in a.scenarios:
            if s.kind != "mockup":
                assert (ROOT / s.file).exists(), s.file


def test_profiles_are_filled():
    for a in apps().values():
        assert 3 <= len(a.problems) <= 5, a.id
        assert a.features and a.audience and a.tone and a.link.startswith("https://"), a.id


def test_every_screen_file_and_icon_exists():
    for a in apps().values():
        for s in a.scenarios:
            for screen in s.screens:
                assert (ROOT / s.file / screen.file).exists(), (a.id, screen.file)
            if s.kind == "screens":
                assert (ROOT / s.file / "icon.png").exists(), a.id


def test_brand_voice_banned_section():
    text = (ROOT / "brand/voice.md").read_text(encoding="utf-8")
    assert "## 금지어" in text
    after = text.split("## 금지어", 1)[1]
    assert [l for l in after.splitlines() if l.startswith("- ")]


def test_assets_present():
    for p in ["assets/fonts/Pretendard-Bold.otf", "assets/fonts/LICENSE.txt",
              "assets/music/calm.mp3", "assets/music/bright.mp3", "assets/music/warm.mp3",
              "assets/music/LICENSES.md", "assets/fixtures/prescription.png"]:
        assert (ROOT / p).stat().st_size > 0, p
    for m in ["calm", "bright", "warm"]:
        assert (ROOT / f"assets/music/{m}.mp3").stat().st_size < 2_000_000


def test_each_app_has_two_crops_inside_image():
    from PIL import Image
    for app in load_apps(Path("apps")).values():
        crops = [(sc, s, c) for sc in app.scenarios for s in sc.screens for c in s.crops]
        assert len(crops) >= 2, app.id
        for sc, s, c in crops:
            w, h = Image.open(Path(sc.file) / s.file).size
            assert 0 <= c.x and 0 <= c.y and c.x + c.w <= w and c.y + c.h <= h, (app.id, s.file, c.name)
