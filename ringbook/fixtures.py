"""The labelled sample calls in fixtures/calls/."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from .profiles import ROOT

FIXTURE_DIR = ROOT / "fixtures" / "calls"


def load_fixtures(profile_id=None):
    fixtures = {}
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if profile_id is None or fixture["profile"] == profile_id:
            fixtures[fixture["id"]] = fixture
    return fixtures


def call_kwargs(fixture):
    """The telephony hand-over for a sample call, as ingest() takes it."""
    call = fixture["call"]
    return {
        "source": "sample",
        "external_id": fixture["id"],
        "caller": call.get("caller"),
        "called": call.get("called"),
        "started_at": datetime.fromisoformat(call["started_at"]),
        "duration": call["duration_seconds"],
        "audio": None,
        "meta": {"fixture": fixture["id"]},
    }


def recent_shift(fixtures, now=None):
    """Whole weeks that move a set of sample calls to the last few days, keeping weekday and time."""
    now = now or datetime.now(UTC)
    latest = max(datetime.fromisoformat(f["call"]["started_at"]) for f in fixtures)
    return timedelta(weeks=max(0, (now - latest) // timedelta(weeks=1)))
