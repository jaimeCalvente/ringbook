"""Local transcription. Skipped unless the local-speech extra is installed (uv sync --extra local-speech).

The first run downloads the Whisper model named in RINGBOOK_TEST_WHISPER_MODEL (default: tiny).
"""
import io
import math
import os
import struct
import wave

import pytest

pytest.importorskip("faster_whisper")

from ringbook.speech import FasterWhisperSpeech


def stereo_wav(seconds=1.0, rate=16000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        frames = bytearray()
        for n in range(int(seconds * rate)):
            tone = int(3000 * math.sin(2 * math.pi * 440 * n / rate))
            frames += struct.pack("<hh", tone, 0)
        audio.writeframes(bytes(frames))
    return buffer.getvalue()


def test_faster_whisper_returns_segments_in_the_common_shape():
    speech = FasterWhisperSpeech(os.getenv("RINGBOOK_TEST_WHISPER_MODEL", "tiny"), device="cpu")
    result = speech.transcribe(stereo_wav(), dual_channel=True, languages=["en"], meta={})
    assert set(result) == {"language", "segments"}
    assert all({"start", "end", "speaker", "text"} <= set(s) for s in result["segments"])
    assert all(s["speaker"] in {"caller", "staff"} for s in result["segments"])
