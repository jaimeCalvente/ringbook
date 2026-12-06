"""The locked PyAV must work with the locked faster-whisper (PyAV 19 broke every transcription)."""

import wave

import pytest


def test_faster_whisper_can_decode_a_wav(tmp_path):
    audio = pytest.importorskip("faster_whisper.audio")
    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\x00\x10" * 8000)
    samples = audio.decode_audio(str(path), sampling_rate=16000)
    assert 15000 < len(samples) < 17000
