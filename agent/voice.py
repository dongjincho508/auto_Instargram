import json
import os
import tempfile
import wave
from pathlib import Path
from typing import Protocol, Sequence

from agent.quality.ko_text import speak_seconds

SAMPLE_RATE = 24000


DEFAULT_HOLD = 1.5  # seconds of silence for a scene with nothing to say


class Spoken(Protocol):
    spoken: str


class TTSEngine(Protocol):
    def synth(self, text: str, out: Path) -> Path: ...


def _load_tts_module():
    from google.cloud import texttospeech

    return texttospeech


class GoogleTTS:
    """Google Cloud TTS, LINEAR16 24kHz WAV. Auth: GCP_TTS_CREDENTIALS_JSON (service account JSON)."""

    def __init__(self, voice: str = "ko-KR-Neural2-A", rate: float = 0.95):
        self.voice = voice
        self.rate = rate

    def synth(self, text: str, out: Path) -> Path:
        tts = _load_tts_module()
        raw = os.environ["GCP_TTS_CREDENTIALS_JSON"]
        json.loads(raw)  # fail early on malformed secret
        with tempfile.TemporaryDirectory() as d:
            cred = Path(d) / "gcp.json"
            cred.write_text(raw, encoding="utf-8")
            cred.chmod(0o600)
            client = tts.TextToSpeechClient.from_service_account_file(str(cred))
        resp = client.synthesize_speech(
            input=tts.SynthesisInput(text=text),
            voice=tts.VoiceSelectionParams(language_code="ko-KR", name=self.voice),
            audio_config=tts.AudioConfig(
                audio_encoding=tts.AudioEncoding.LINEAR16,
                sample_rate_hertz=SAMPLE_RATE,
                speaking_rate=self.rate,
            ),
        )
        out = Path(out)
        out.write_bytes(resp.audio_content)
        return out


class FakeTTS:
    """Silent WAV of speak_seconds length (tests)."""

    def __init__(self, spm: int = 330):
        self.spm = spm

    def synth(self, text: str, out: Path) -> Path:
        _write_silence(Path(out), speak_seconds(text, self.spm))
        return Path(out)


def _write_silence(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * round(seconds * SAMPLE_RATE))


def synthesize_beats(engine: TTSEngine, beats: Sequence[Spoken], out_dir: Path,
                     gap: float = 0.15) -> tuple[Path, list[float]]:
    """One WAV for all beats (scenes) with a short gap between; returns it and each beat's start.

    A beat with empty `spoken` gets `hold` seconds (default 1.5) of silence instead of speech.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gap_frames = round(gap * SAMPLE_RATE)
    starts: list[float] = []
    pos = 0  # frames
    voice = out_dir / "voice.wav"
    with wave.open(str(voice), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(SAMPLE_RATE)
        for i, beat in enumerate(beats):
            if beat.spoken.strip():
                part = engine.synth(beat.spoken, out_dir / f"beat_{i:02d}.wav")
                with wave.open(str(part), "rb") as src:
                    if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (SAMPLE_RATE, 1, 2):
                        raise ValueError(f"unexpected WAV format from TTS: {part}")
                    frames = src.readframes(src.getnframes())
            else:
                hold = getattr(beat, "hold", None) or DEFAULT_HOLD
                frames = b"\x00\x00" * round(hold * SAMPLE_RATE)
            starts.append(pos / SAMPLE_RATE)
            dst.writeframes(frames)
            pos += len(frames) // 2
            if i < len(beats) - 1:
                dst.writeframes(b"\x00\x00" * gap_frames)
                pos += gap_frames
    return voice, starts
