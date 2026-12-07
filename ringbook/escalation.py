"""Escalation on an industrial service line: which calls go to the on-call engineer at once.

The rule is asymmetric on purpose: evidence of urgency escalates, and the absence of evidence never makes a call
routine. Code decides, in this order:

1. urgent words (the profile's escalation_keywords) in the caller's turns, checked right after transcription and
   before any model, so it works when the model is down; the urgent key on the live call counts the same way;
2. the call type: an escalation type, a call that fits no type, or a model answer that could not be used;
3. field values: for example production_status accepted as "stopped" or safety accepted as "hazard";
4. unknown is not routine: on a fault call, a must_establish field that is missing or was rejected.

Escalation wins over booking. Nothing here applies to a profile without a service_line block.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from .evidence import contains, normalise
from .store import connect, now_iso

WORDS = "Escalated: urgent words heard ({words})"
KEY = "Escalated: the caller pressed the urgent key"
TYPE = "Escalated: {type} call"
UNCLASSIFIED = "Escalated: the call fits no call type"
MODEL = "Escalated: the model's answer could not be used"
VALUE = "Escalated: {field} is {value}"
UNKNOWN = "Escalated: {field} not established on a fault call"


def english(name):
    return name.replace("_", " ").capitalize()


def urgent_words(profile, segments):
    """The profile's escalation keywords found in what the caller said (a mixed recording counts as the caller).
    One word matches whole words that start with it, as choice keywords do; several words match as a phrase."""
    line = profile.service_line
    if not line:
        return []
    texts = [normalise(s.get("text", "")) for s in segments if s.get("speaker", "unknown") in {"caller", "unknown"}]
    found = []
    for keyword in line.escalation_keywords:
        words = normalise(keyword).split()
        if not words:
            continue
        for text in texts:
            if (any(token.startswith(words[0]) for token in text.split()) if len(words) == 1
                    else contains(text, " ".join(words))):
                found.append(keyword)
                break
    return found


def by_type(profile, call_type, *, model_failed=False):
    """Reasons from the classification: an escalation type, a call that fits no type, an unusable answer."""
    line = profile.service_line
    if not line:
        return []
    if model_failed:
        return [MODEL] if line.escalate_unclassified else []
    if call_type in line.escalate_types:
        return [TYPE.format(type=english(call_type))]
    if call_type == "other" and line.escalate_unclassified:
        return [UNCLASSIFIED]
    return []


def by_fields(profile, call_type, results):
    """Reasons from the checked fields. An urgent value (production stopped, a hazard) escalates whatever type the
    call was given, so a fault the model took for maintenance still escalates; a value that must be established
    only counts on a fault call. results maps a field name to its check result (an object with status and value,
    or the same as a dict); a field that was never extracted counts as missing."""
    line = profile.service_line
    if not line:
        return []
    reasons = []
    for name, values in line.escalate_values.items():
        status, value = outcome(results.get(name))
        if status == "accepted" and value in values:
            reasons.append(VALUE.format(field=english(name), value=english(value)))
    if call_type not in line.triage_types:
        return reasons
    for name in line.must_establish:
        status, _ = outcome(results.get(name))
        if status != "accepted":
            reasons.append(UNKNOWN.format(field=english(name)))
    return reasons


def outcome(result):
    if result is None:
        return "missing", None
    if isinstance(result, dict):
        return result.get("status"), result.get("value")
    return result.status, result.value


def merge(meta, reasons, *, early=False):
    """Add reasons to a call's escalation record (kept in its meta). Returns the new meta."""
    record = dict(meta.get("escalation") or {"reasons": [], "at": now_iso()})
    record["reasons"] = [*record["reasons"], *[r for r in reasons if r not in record["reasons"]]]
    if early:
        record["early"] = True
    return {**meta, "escalation": record}


def reasons_of(meta):
    return list((meta.get("escalation") or {}).get("reasons") or [])


def take(meta, actor):
    record = dict(meta["escalation"])
    record.update({"taken_by": actor, "taken_at": now_iso()})
    return {**meta, "escalation": record}


def backups_due(services, now=None):
    """Escalated calls nobody has taken within backup_after_minutes, whose backup has not been alerted yet."""
    line = services.profile.service_line
    if not line or line.backup.empty:
        return []
    now = now or datetime.now(UTC)
    limit = now - timedelta(minutes=line.backup_after_minutes)
    with connect(services.db) as conn:
        rows = conn.execute(
            "SELECT id, meta FROM calls WHERE profile_id=? AND state='needs_staff' AND resolution IS NULL"
            " AND json_extract(meta, '$.escalation') IS NOT NULL", (services.profile.id,)).fetchall()
        sent = {r["call_id"] for r in conn.execute(
            "SELECT DISTINCT call_id FROM deliveries WHERE channel LIKE 'escalation_backup:%' AND status='sent'")}
    due = []
    for row in rows:
        record = json.loads(row["meta"])["escalation"]
        if record.get("taken_by") or row["id"] in sent:
            continue
        if datetime.fromisoformat(record["at"]) <= limit:
            due.append(row["id"])
    return due


def send_backups(services, now=None):
    """Alert the backup list for every escalation still untaken. Returns how many calls were sent on."""
    due = backups_due(services, now)
    for call_id in due:
        services.notifier.escalation(call_id, kind="escalation_backup")
    return len(due)
