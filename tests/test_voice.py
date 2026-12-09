import json
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import voice
from agent.models import Scene
from agent.voice import FakeTTS, GoogleTTS, synthesize_beats


def test_synthesize_beats_starts(tmp_path):
    wav, starts = synthesize_beats(FakeTTS(330), [Scene(template="point", spoken="가" * 11)] * 3, tmp_path)
    assert starts[0] == 0 and starts[1] == pytest.approx(2.15, abs=0.05)
    assert starts[2] == pytest.approx(4.30, abs=0.05)
    with wave.open(str(wav)) as w:
        assert w.getframerate() == 24000
        assert w.getnframes() / 24000 == pytest.approx(6.30, abs=0.05)


def test_silent_scene_writes_hold_seconds(tmp_path):
    class NoTTS:
        def synth(self, text, out):
            raise AssertionError("TTS must not be called for a silent scene")

    scenes = [Scene(template="chat", hold=2.0)]
    voice_f, starts = synthesize_beats(NoTTS(), scenes, tmp_path)
    with wave.open(str(voice_f)) as w:
        assert w.getnframes() / 24000 == pytest.approx(2.0, abs=0.01)


def test_silent_then_spoken_starts(tmp_path):
    scenes = [Scene(template="chat"), Scene(template="title", title="t", spoken="가" * 11)]
    _, starts = synthesize_beats(FakeTTS(330), scenes, tmp_path)
    assert starts[1] == pytest.approx(1.65, abs=0.01)  # default hold 1.5 + gap 0.15


def test_fake_tts_duration(tmp_path):
    out = FakeTTS(330).synth("가" * 11, tmp_path / "a.wav")
    with wave.open(str(out)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(2.0, abs=0.01)


def test_google_tts_uses_linear16_24k(tmp_path, monkeypatch):
    monkeypatch.setenv("GCP_TTS_CREDENTIALS_JSON", json.dumps({"type": "service_account"}))
    client = MagicMock()
    client.synthesize_speech.return_value = SimpleNamespace(audio_content=b"RIFFdata")
    fake_module = MagicMock()
    fake_module.TextToSpeechClient.from_service_account_file.return_value = client
    monkeypatch.setattr(voice, "_load_tts_module", lambda: fake_module)
    out = GoogleTTS("ko-KR-Neural2-A", 0.95).synth("안녕하세요", tmp_path / "o.wav")
    assert out.read_bytes() == b"RIFFdata"
    fake_module.AudioConfig.assert_called_once()
    kw = fake_module.AudioConfig.call_args.kwargs
    assert kw["sample_rate_hertz"] == 24000 and kw["speaking_rate"] == 0.95
    assert kw["audio_encoding"] == fake_module.AudioEncoding.LINEAR16
    fake_module.VoiceSelectionParams.assert_called_once_with(language_code="ko-KR", name="ko-KR-Neural2-A")
