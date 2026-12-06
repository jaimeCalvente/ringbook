"""Splitting a two-channel recording into one mono recording per side, with the standard library only.

Twilio's dual-channel recordings carry one side of the call per channel. Transcribing each channel on its own
gives every turn a reliable speaker (caller or staff) without guessing from the mixed sound, which is what lets
the confirmation check require the caller's own words.
"""
from __future__ import annotations

import io
import sys
import wave
from array import array

TYPECODES = {1: "B", 2: "h", 4: "i"}
# Below this share of full scale a channel is treated as silence, so a model is not asked to transcribe
# line noise (Whisper tends to invent text for silence).
SILENCE_PEAK = 0.004


class AudioError(Exception):
    """The recording is not a PCM WAV file this module can split."""


def split_channels(data: bytes):
    """Return (first_channel_wav, second_channel_wav, silent) for a stereo PCM WAV.

    silent is a pair of booleans: whether each channel holds nothing but silence.
    """
    try:
        with wave.open(io.BytesIO(data)) as source:
            channels, width, rate = source.getnchannels(), source.getsampwidth(), source.getframerate()
            frames = source.readframes(source.getnframes())
    except (wave.Error, EOFError) as error:
        raise AudioError(f"not a PCM WAV file ({error})") from None
    if channels != 2:
        raise AudioError(f"expected 2 channels, found {channels}")
    if width not in TYPECODES:
        raise AudioError(f"{width * 8}-bit audio is not supported")
    samples = array(TYPECODES[width])
    samples.frombytes(frames[: len(frames) - len(frames) % (width * 2)])
    if sys.byteorder == "big":  # WAV samples are little-endian
        samples.byteswap()
    sides = (samples[0::2], samples[1::2])
    full_scale = 128 if width == 1 else 2 ** (8 * width - 1)
    silent = tuple(not side or max(abs(v - 128) if width == 1 else abs(v) for v in side) / full_scale < SILENCE_PEAK
                   for side in sides)
    return (*(mono(side, width, rate) for side in sides), silent)


def mono(samples, width, rate):
    if sys.byteorder == "big":
        samples = array(samples.typecode, samples)
        samples.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(width)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())
    return buffer.getvalue()
