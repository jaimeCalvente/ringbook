"""Speech to text. Every provider returns {"language": ..., "segments": [{start, end, speaker, text}]}.

Speakers are "caller" and "staff" when the recording has one channel per side (Twilio
dual-channel recordings do), and "unknown" for a mixed recording.
"""
from __future__ import annotations

import io
import tempfile
from pathlib import Path

import httpx

from .router import ModelError, ModelUnavailable


class FakeSpeech:
    label = "sample transcripts (fake provider)"
    host = None
    needs_audio = False

    def __init__(self, fixtures):
        self.fixtures = fixtures

    def transcribe(self, audio, *, dual_channel, languages, meta):
        fixture = self.fixtures.get(meta.get("fixture", ""))
        if not fixture:
            raise ModelError("the fake speech provider only knows the sample calls")
        return fixture["transcript"]


class FasterWhisperSpeech:
    """Local transcription. Needs the local-speech extra: uv sync --extra local-speech."""

    host = None

    def __init__(self, model_size="small", device="auto"):
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise ModelError("faster-whisper is not installed; run uv sync --extra local-speech") from None
        self.label = f"faster-whisper {model_size} (local)"
        self.model = WhisperModel(model_size, device=device, compute_type="int8")

    def _segments(self, audio, language, speaker):
        segments, info = self.model.transcribe(audio, language=language, vad_filter=True, beam_size=5)
        return info.language, [
            {"start": round(s.start, 2), "end": round(s.end, 2), "speaker": speaker, "text": s.text.strip()}
            for s in segments if s.text.strip()
        ]

    def transcribe(self, audio, *, dual_channel, languages, meta):
        from faster_whisper.audio import decode_audio

        language = languages[0] if len(languages) == 1 else None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "call"
            path.write_bytes(audio)
            if dual_channel:
                # Twilio puts the caller on the first channel and the person answering on the second.
                caller, staff = decode_audio(str(path), split_stereo=True)
                detected, first = self._segments(caller, language, "caller")
                _, second = self._segments(staff, language or detected, "staff")
                segments = sorted(first + second, key=lambda s: s["start"])
            else:
                detected, segments = self._segments(str(path), language, "unknown")
        return {"language": detected, "segments": segments}


class OpenAICompatibleSpeech:
    """A cloud or self-hosted /audio/transcriptions endpoint (OpenAI, Azure OpenAI, a local whisper server)."""

    def __init__(self, endpoint, policy, *, timeout=300, transport=None):
        self.endpoint = endpoint
        self.policy = policy
        self.url = endpoint.base_url.rstrip("/") + "/audio/transcriptions"
        self.host = policy.check(self.url)
        self.label = f"{endpoint.model} at {self.host}"
        self.client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def transcribe(self, audio, *, dual_channel, languages, meta):
        self.policy.check(self.url)
        data = {"model": self.endpoint.model, "response_format": "verbose_json"}
        if len(languages) == 1:
            data["language"] = languages[0]
        headers = {"Authorization": f"Bearer {self.endpoint.api_key}"} if self.endpoint.api_key else {}
        try:
            response = self.client.post(self.url, data=data, headers=headers,
                                        files={"file": ("call.wav", io.BytesIO(audio), "audio/wav")})
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPError as error:
            raise ModelUnavailable(f"transcription endpoint failed: {type(error).__name__}") from None
        segments = [
            {"start": s.get("start", 0), "end": s.get("end", 0), "speaker": "unknown", "text": s["text"].strip()}
            for s in body.get("segments") or [] if s.get("text", "").strip()
        ]
        if not segments and body.get("text", "").strip():
            segments = [{"start": 0, "end": 0, "speaker": "unknown", "text": body["text"].strip()}]
        return {"language": body.get("language") or (languages[0] if languages else None), "segments": segments}
