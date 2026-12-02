"""Speech to text. Every provider returns {"language": ..., "segments": [{start, end, speaker, text}]}.

Speakers are "caller" and "staff" when the recording has one channel per side (Twilio
dual-channel recordings do), and "unknown" for a mixed recording.
"""
from __future__ import annotations

import io
import logging
import tempfile
from pathlib import Path

import httpx

from .audio import AudioError, split_channels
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


log = logging.getLogger("ringbook.speech")


def channel_order(meta):
    """Which channel holds the caller. Twilio puts the caller (the parent call) on the first channel; the profile
    can say otherwise (telephony.caller_channel) if a real test call shows the opposite."""
    return ("staff", "caller") if (meta or {}).get("caller_channel") == "right" else ("caller", "staff")


class ChannelSpeech:
    """A provider that transcribes mono audio. For a two-channel recording the channels are split first and
    transcribed one by one, so each segment is labelled caller or staff, whichever provider is used."""

    def transcribe(self, audio, *, dual_channel, languages, meta):
        if dual_channel:
            try:
                first, second, silent = split_channels(audio)
            except AudioError as error:
                # Better a transcript without speakers than none; the confirmation check then sends it to staff.
                log.warning("Could not split the channels (%s); transcribing the mixed recording", error)
            else:
                order = channel_order(meta)
                return self.transcribe_sides(dict(zip(order, (first, second), strict=True)),
                                             dict(zip(order, silent, strict=True)), languages)
        language, segments = self.transcribe_mono(audio, languages, "unknown")
        return {"language": language, "segments": segments}

    def transcribe_sides(self, audio_by_speaker, silent, languages):
        found, segments = None, []
        for speaker in ("caller", "staff"):
            if silent[speaker]:
                continue
            hint = languages if found is None or len(languages) == 1 else [found]
            language, part = self.transcribe_mono(audio_by_speaker[speaker], hint, speaker)
            found = found or language
            segments += part
        return {"language": found or (languages[0] if languages else None),
                "segments": sorted(segments, key=lambda s: (s["start"], s["speaker"] != "caller"))}

    def transcribe_mono(self, audio, languages, speaker):
        raise NotImplementedError


class FasterWhisperSpeech(ChannelSpeech):
    """Local transcription. Needs the local-speech extra: uv sync --extra local-speech."""

    host = None

    def __init__(self, model_size="small", device="auto", *, model=None):
        self.label = f"faster-whisper {model_size} (local)"
        if model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                raise ModelError("faster-whisper is not installed; run uv sync --extra local-speech") from None
            model = WhisperModel(model_size, device=device, compute_type="int8")
        self.model = model

    def warm_up(self):
        """Transcribe a second of silence so the first real call does not pay for loading the model's kernels."""
        from array import array

        from .audio import mono

        self.transcribe_mono(mono(array("h", [0] * 16000), 2, 16000), ["en"], "unknown")

    def transcribe_mono(self, audio, languages, speaker):
        language = languages[0] if len(languages) == 1 else None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audio"
            path.write_bytes(audio)
            segments, info = self.model.transcribe(str(path), language=language, vad_filter=True, beam_size=5)
            return info.language, [
                {"start": round(s.start, 2), "end": round(s.end, 2), "speaker": speaker, "text": s.text.strip()}
                for s in segments if s.text.strip()
            ]


class OpenAICompatibleSpeech(ChannelSpeech):
    """A cloud or self-hosted /audio/transcriptions endpoint (OpenAI, Azure OpenAI, a local whisper server)."""

    def __init__(self, endpoint, policy, *, timeout=300, transport=None):
        self.endpoint = endpoint
        self.policy = policy
        self.url = endpoint.base_url.rstrip("/") + "/audio/transcriptions"
        self.host = policy.check(self.url)
        self.label = f"{endpoint.model} at {self.host}"
        self.client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def transcribe_mono(self, audio, languages, speaker):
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
            {"start": s.get("start", 0), "end": s.get("end", 0), "speaker": speaker, "text": s["text"].strip()}
            for s in body.get("segments") or [] if s.get("text", "").strip()
        ]
        if not segments and body.get("text", "").strip():
            segments = [{"start": 0, "end": 0, "speaker": speaker, "text": body["text"].strip()}]
        return body.get("language") or (languages[0] if len(languages) == 1 else None), segments
