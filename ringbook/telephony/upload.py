"""Recordings from an on-site phone system (3CX, Starface, Asterisk, a CompanyFlex SIP trunk PBX).

Either an HTTPS multipart upload signed with HMAC-SHA256, or a watched folder that the phone
system writes into. examples/asterisk/ has a dialplan and a script that does the upload.

The signature covers the timestamp and, one per line, the call id, caller, called number,
start time, duration and the SHA-256 of the audio:

    message = "{timestamp}." + "\\n".join([call_id, caller, called, started_at, duration, sha256])
    X-Ringbook-Signature: v1=hex(HMAC-SHA256(secret, message))
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path

from ..pipeline import ingest

log = logging.getLogger("ringbook.upload")
AUDIO_TYPES = {".wav", ".mp3", ".ogg", ".opus", ".m4a", ".flac", ".gsm"}


def upload_message(call_id, caller, called, started_at, duration, audio: bytes):
    lines = [call_id, caller or "", called or "", started_at, str(duration), hashlib.sha256(audio).hexdigest()]
    return "\n".join(lines).encode()


def parse_start(text):
    started = datetime.fromisoformat(text)
    if started.tzinfo is None:
        raise ValueError("started_at needs a UTC offset, for example 2026-11-23T09:14:00+01:00")
    return started.astimezone(UTC)


def ingest_folder(services, folder: Path):
    """Pick up every complete recording (audio plus a .json sidecar) and remove it from the folder."""
    created = []
    for sidecar in sorted(folder.glob("*.json")):
        try:
            info = json.loads(sidecar.read_text(encoding="utf-8"))
            audio_path = folder / Path(info["audio"]).name
            if audio_path.suffix.lower() not in AUDIO_TYPES:
                raise ValueError("unsupported audio type")
            if not audio_path.exists():
                continue  # the phone system is still writing it
            call_id, new = ingest(
                services, source="folder", external_id=str(info["call_id"]), caller=info.get("caller"),
                called=info.get("called"), started_at=parse_start(info["started_at"]),
                duration=int(info["duration_seconds"]), audio=audio_path.read_bytes(),
                meta={"dual_channel": bool(info.get("dual_channel"))},
            )
        except (OSError, KeyError, ValueError, TypeError) as error:
            log.warning("Recording %s could not be read: %s", sidecar.name, type(error).__name__)
            rejected = folder / "rejected"
            rejected.mkdir(exist_ok=True)
            shutil.move(sidecar, rejected / sidecar.name)
            continue
        audio_path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        if new:
            created.append(call_id)
    return created
