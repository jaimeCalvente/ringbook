"""Two-channel recordings are split into caller and staff before transcription, with either speech backend."""
import io
import math
import re
import struct
import wave
from types import SimpleNamespace

import httpx
import pytest

from ringbook.audio import AudioError, split_channels
from ringbook.config import ModelEndpoint
from ringbook.pipeline import Pipeline, ingest
from ringbook.profiles import ModelPrivacy
from ringbook.router import HostPolicy
from ringbook.speech import FasterWhisperSpeech, OpenAICompatibleSpeech

CALLER_LEVEL, STAFF_LEVEL = 9000, 3000
CALLER_TEXT = "Hallo, ich brauche einen Termin für meine Waschmaschine."
STAFF_TEXT = "Kühn Hausgeräteservice, guten Tag."


def stereo_wav(left=CALLER_LEVEL, right=STAFF_LEVEL, seconds=0.5, rate=8000):
    """A deterministic two-channel recording: a tone on each channel at its own level (0 is silence)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        frames = bytearray()
        for n in range(int(seconds * rate)):
            wave_ = math.sin(2 * math.pi * 440 * n / rate)
            frames += struct.pack("<hh", int(left * wave_), int(right * wave_))
        audio.writeframes(bytes(frames))
    return buffer.getvalue()


def peak(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as audio:
        assert audio.getnchannels() == 1
        data = audio.readframes(audio.getnframes())
    return max(abs(v) for v in struct.unpack(f"<{len(data) // 2}h", data))


def which_side(wav_bytes):
    """What a transcription model would hear: the loud channel is the caller, the quieter one the staff."""
    return "caller" if peak(wav_bytes) > 6000 else "staff"


ANSWERS = {
    "caller": [{"start": 4.0, "end": 8.0, "text": CALLER_TEXT}],
    "staff": [{"start": 0.0, "end": 3.0, "text": STAFF_TEXT}, {"start": 9.0, "end": 12.0, "text": "Gern, Dienstag?"}],
}


def test_the_channels_are_separated_exactly():
    first, second, silent = split_channels(stereo_wav())
    assert peak(first) > 8500 and 2500 < peak(second) < 3100
    assert silent == (False, False)


def test_a_silent_channel_is_reported_and_other_formats_are_refused():
    assert split_channels(stereo_wav(right=0))[2] == (False, True)
    with pytest.raises(AudioError, match="not a PCM WAV"):
        split_channels(b"RIFF....WAVEfmt not really audio")
    mono = io.BytesIO()
    with wave.open(mono, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x01" * 100)
    with pytest.raises(AudioError, match="expected 2 channels"):
        split_channels(mono.getvalue())


def openai_speech(requests):
    def handler(request):
        match = re.search(rb"(RIFF.*?WAVE.*)\r\n--", request.content, re.DOTALL)
        side = which_side(match[1])
        requests.append(side)
        segments = [{**s, "id": n} for n, s in enumerate(ANSWERS[side])]
        return httpx.Response(200, json={"language": "de", "text": " ".join(s["text"] for s in segments),
                                         "segments": segments})

    endpoint = ModelEndpoint(provider="openai_compatible", base_url="https://stt.example.test/v1", model="whisper-1")
    policy = HostPolicy.combine(ModelPrivacy(mode="allowlist", allowed_hosts=["stt.example.test"]))
    return OpenAICompatibleSpeech(endpoint, policy, transport=httpx.MockTransport(handler))


class FakeWhisper:
    """Stands in for faster-whisper's model: reads the file it is given and answers by what it hears."""

    def __init__(self, requests):
        self.requests = requests

    def transcribe(self, path, **options):
        side = which_side(open(path, "rb").read())  # noqa: SIM115 (a short-lived read of a temporary file)
        self.requests.append(side)
        segments = [SimpleNamespace(**s) for s in ANSWERS[side]]
        return segments, SimpleNamespace(language="de")


def backends():
    requests = []
    return {"openai-compatible": (openai_speech(requests), requests),
            "faster-whisper": (FasterWhisperSpeech(model=FakeWhisper(requests)), requests)}


@pytest.fixture(params=["openai-compatible", "faster-whisper"])
def backend(request):
    return backends()[request.param]


def test_each_turn_is_attributed_to_the_right_side_and_ordered_in_time(backend):
    speech, requests = backend
    result = speech.transcribe(stereo_wav(), dual_channel=True, languages=["de"], meta={})
    assert sorted(requests) == ["caller", "staff"]
    assert [(s["speaker"], s["text"]) for s in result["segments"]] == [
        ("staff", STAFF_TEXT), ("caller", CALLER_TEXT), ("staff", "Gern, Dienstag?")]
    assert result["language"] == "de"
    assert all({"start", "end", "speaker", "text"} <= set(s) for s in result["segments"])


def test_a_profile_can_say_the_caller_is_on_the_right_channel(backend):
    speech, _ = backend
    # The loud channel is now on the right, as a real test call might show for another carrier.
    result = speech.transcribe(stereo_wav(left=STAFF_LEVEL, right=CALLER_LEVEL), dual_channel=True,
                               languages=["de"], meta={"caller_channel": "right"})
    assert [(s["speaker"], s["text"]) for s in result["segments"]][1] == ("caller", CALLER_TEXT)


def test_a_silent_channel_is_not_sent_to_the_model(backend):
    speech, requests = backend
    result = speech.transcribe(stereo_wav(right=0), dual_channel=True, languages=["de"], meta={})
    assert requests == ["caller"]
    assert {s["speaker"] for s in result["segments"]} == {"caller"}


def test_a_mono_recording_stays_one_unlabelled_stream(backend):
    speech, requests = backend
    mono = split_channels(stereo_wav())[0]
    result = speech.transcribe(mono, dual_channel=False, languages=["de"], meta={})
    assert len(requests) == 1 and {s["speaker"] for s in result["segments"]} == {"unknown"}


def test_an_unsplittable_recording_is_transcribed_as_mixed_audio_not_dropped():
    speech = FasterWhisperSpeech(model=FakeWhisper([]))
    speech.model.transcribe = lambda path, **options: (
        [SimpleNamespace(start=0.0, end=1.0, text="Hallo")], SimpleNamespace(language="de"))
    result = speech.transcribe(b"RIFF....WAVEfmt not audio", dual_channel=True, languages=["de"], meta={})
    assert [(s["speaker"], s["text"]) for s in result["segments"]] == [("unknown", "Hallo")]


@pytest.mark.parametrize("side", ["left", "right"])
def test_the_pipeline_stores_labelled_segments_for_a_stereo_call(services_for, side):
    requests = []
    services = services_for(stt=openai_speech(requests))
    profile = services.profile
    telephony = profile.telephony.model_copy(update={"caller_channel": side})
    services.profile = profile.model_copy(update={"telephony": telephony})
    audio = stereo_wav() if side == "left" else stereo_wav(left=STAFF_LEVEL, right=CALLER_LEVEL)
    from datetime import UTC, datetime

    call_id, _ = ingest(services, source="twilio", external_id="CA9", caller="+4915199990311", called="+493099990100",
                        started_at=datetime(2026, 11, 23, 8, 14, tzinfo=UTC), duration=60, audio=audio,
                        meta={"dual_channel": True})
    pipeline = Pipeline(services)
    pipeline.store(pipeline.load(call_id))
    pipeline.transcribe(pipeline.load(call_id))
    transcript = pipeline.load(call_id).decrypt_json("transcript_enc")
    assert [s["speaker"] for s in transcript["segments"]] == ["staff", "caller", "staff"]
    assert transcript["segments"][1]["text"] == CALLER_TEXT
