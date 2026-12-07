"""Run the labelled sample calls through the real pipeline and score the result.

    uv run python -m ringbook.evaluate --provider fake
    uv run python -m ringbook.evaluate --provider fake --lang de      # the 48 synthetic German calls (also en, es)
    uv run python -m ringbook.evaluate --provider ollama --model qwen3.5:4b --write

Transcripts always come from the fixtures (there is no audio), so this measures
classification, extraction and the checks, not speech recognition.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet

from .config import ModelEndpoint, Settings, env
from .crypto import Vault
from .destinations.builtin import JobBoard
from .escalation import reasons_of
from .evidence import normalise
from .fixtures import call_kwargs, load_fixtures
from .geocode import FakeGeocoder
from .notify import Notifier
from .pipeline import Pipeline, Services, ingest
from .profiles import ROOT, load_profile
from .router import ChatClient, FakeChat, HostPolicy
from .speech import FakeSpeech
from .store import connect, migrate

RESULTS = ROOT / "evaluation" / "results.md"
SETS = ROOT / "evaluation" / "sets"


def load_set(lang):
    """The synthetic calls of one language, written by evaluation/generate_sets.py."""
    return {f["id"]: f for f in (json.loads(p.read_text(encoding="utf-8")) for p in sorted((SETS / lang).glob("*.json")))}


def same(expected, actual):
    if expected is None:
        return actual is None
    if isinstance(expected, dict) or actual is None:
        return expected == actual
    return normalise(str(expected)) == normalise(str(actual))


def run_one(fixture, endpoint, folder: Path):
    profile = load_profile(fixture["profile"])
    settings = Settings(data_dir=folder, profile=profile.id, encryption_keys=[Fernet.generate_key().decode()],
                        secret_key=b"e" * 32, hash_key=b"h" * 32)
    migrate(settings.db_path)
    policy = HostPolicy.combine(profile.model_privacy)
    fixtures = {fixture["id"]: fixture}
    llm = FakeChat(fixtures) if endpoint.provider == "fake" else ChatClient(endpoint, policy)
    vault = Vault(settings.encryption_keys)
    services = Services(settings=settings, profile=profile, vault=vault, llm=llm,
                        stt=FakeSpeech(fixtures), destination=JobBoard(settings.db_path, vault, settings.hash_key),
                        notifier=Notifier(settings, profile), policy=policy,
                        # The evaluation measures extraction; its addresses are fictional, so they are found as heard.
                        geocoder=FakeGeocoder())
    for number, customer in enumerate(fixture["setup"]["customers"]):
        services.destination.create_customer(customer, f"setup:{number}")
    started = time.perf_counter()
    call_id, _ = ingest(services, **call_kwargs(fixture))
    pipeline = Pipeline(services)
    pipeline.run(call_id)
    seconds = time.perf_counter() - started
    call = pipeline.load(call_id)
    extraction = call.decrypt_json("extraction_enc") or {}
    accepted = {name: f["value"] for name, f in extraction.get("fields", {}).items() if f["status"] == "accepted"}
    with connect(settings.db_path) as conn:
        customers = conn.execute("SELECT COUNT(*) FROM jb_customers").fetchone()[0]
    meta = call.meta
    return {"id": fixture["id"], "state": call.state, "outcome": outcome_of(call.state, meta),
            "call_type": call.call_type, "accepted": accepted,
            "reasons": json.loads(call.reasons), "customers": customers, "seconds": seconds,
            "language": call.row["language"], "mixed": bool(meta.get("mixed_languages")),
            "languages_seen": meta.get("languages_seen") or []}


def outcome_of(state, meta):
    """The outcome a call is scored on: its state, except that a service-line call escalated to the on-call
    engineer (it waits for staff, with an escalation record) counts as "escalated"."""
    return "escalated" if state == "needs_staff" and reasons_of(meta) else state


def score(fixtures, results):
    rows = []
    type_total = type_right = outcome_right = field_total = field_right = 0
    wrong_bookings = missed = duplicates = staff = booked = booked_right = 0
    language_total = language_right = mixed_total = mixed_right = mixed_false = 0
    escalations_expected = escalations_missed = escalations_unexpected = escalated = escalated_right = 0
    for fixture, result in zip(fixtures, results, strict=True):
        expected = fixture["expected"]
        got = result.get("outcome", result["state"])
        type_ok = expected["call_type"] is None or result["call_type"] == expected["call_type"]
        if expected["call_type"] is not None:
            type_total += 1
            type_right += type_ok
        outcome_ok = got == expected["outcome"]
        outcome_right += outcome_ok
        escalations_expected += expected["outcome"] == "escalated"
        escalations_missed += expected["outcome"] == "escalated" and got != "escalated"
        escalations_unexpected += got == "escalated" and expected["outcome"] != "escalated"
        if got == "escalated":
            escalated += 1
            escalated_right += expected["outcome"] == "escalated"
        fields_ok = 0
        for name, value in expected["fields"].items():
            field_total += 1
            ok = same(value, result["accepted"].get(name))
            field_right += ok
            fields_ok += ok
        if result["state"] == "booked" and expected["outcome"] != "booked":
            wrong_bookings += 1
        if expected["outcome"] == "booked" and result["state"] != "booked":
            missed += 1
        if result["customers"] > len(fixture["setup"]["customers"]) and expected.get("existing_customer"):
            duplicates += 1
        staff += result["state"] == "needs_staff"
        if result["state"] == "booked":
            booked += 1
            booked_right += expected["outcome"] == "booked"
        if expected.get("language") and result["state"] != "ignored":
            language_total += 1
            language_right += result["language"] == expected["language"]
            mixed_total += bool(expected.get("mixed"))
            mixed_right += bool(expected.get("mixed")) and result["mixed"]
            mixed_false += (not expected.get("mixed")) and result["mixed"]
        rows.append((fixture["id"], expected["outcome"], got, expected["call_type"] or "-",
                     result["call_type"] or "-", f"{fields_ok}/{len(expected['fields'])}", f"{result['seconds']:.1f}",
                     "; ".join(result["reasons"]) or "-"))
    summary = {
        "calls": len(results),
        "call_type_accuracy": (type_right, type_total),
        "outcome_accuracy": (outcome_right, len(results)),
        "field_accuracy": (field_right, field_total),
        "wrong_bookings": wrong_bookings,
        "missed_bookings": missed,
        "duplicate_customers": duplicates,
        "needs_staff_rate": (staff, len(results)),
        "booking_precision": (booked_right, booked),
        "language_accuracy": (language_right, language_total),
        "mixed_found": (mixed_right, mixed_total),
        "mixed_false": mixed_false,
        "escalations_expected": escalations_expected,
        "escalations_missed": escalations_missed,
        "escalations_unexpected": escalations_unexpected,
        "escalation_precision": (escalated_right, escalated),
    }
    return summary, rows


def ratio(pair):
    right, total = pair
    return f"{right}/{total} ({100 * right / total:.0f}%)" if total else "n/a"


def language_rows(summary):
    if not summary["language_accuracy"][1]:
        return []
    return [f"| Language detected correctly | {ratio(summary['language_accuracy'])} |",
            f"| Mixed-language calls recognised | {ratio(summary['mixed_found'])} |",
            f"| Calls wrongly marked as mixed | {summary['mixed_false']} |"]


def escalation_rows(summary):
    """Shown when the run holds service-line calls: an urgent call that was not escalated is the worst miss."""
    if not (summary["escalations_expected"] or summary["escalation_precision"][1]):
        return []
    return [f"| Escalations missed (urgent call not escalated) | {summary['escalations_missed']} |",
            f"| Escalations not expected (over-escalation) | {summary['escalations_unexpected']} |",
            f"| Escalation precision (escalations that were right) | {ratio(summary['escalation_precision'])} |"]


def report(label, summary, rows):
    lines = [
        f"### {label}",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Call type accuracy | {ratio(summary['call_type_accuracy'])} |",
        f"| Outcome accuracy (booked, needs staff, escalated, ignored) | {ratio(summary['outcome_accuracy'])} |",
        f"| Field accuracy (accepted value matches the label) | {ratio(summary['field_accuracy'])} |",
        f"| Bookings created that should not have been | {summary['wrong_bookings']} |",
        f"| Bookings missed (sent to staff instead) | {summary['missed_bookings']} |",
        f"| Duplicate customers created | {summary['duplicate_customers']} |",
        f"| Needs-staff rate | {ratio(summary['needs_staff_rate'])} |",
        f"| Booking precision (bookings made that were right) | {ratio(summary['booking_precision'])} |",
        *escalation_rows(summary),
        *language_rows(summary),
        "",
        "| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *[f"| {' | '.join(row)} |" for row in rows],
        "",
    ]
    return "\n".join(lines)


def write_section(key, text):
    content = RESULTS.read_text(encoding="utf-8") if RESULTS.exists() else "# Evaluation results\n"
    start, end = f"<!-- run:{key} -->", f"<!-- /run:{key} -->"
    block = f"{start}\n{text}{end}"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    content = pattern.sub(lambda _: block, content) if pattern.search(content) else content.rstrip() + "\n\n" + block
    RESULTS.write_text(content.rstrip() + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m ringbook.evaluate")
    parser.add_argument("--provider", choices=["fake", "ollama", "openai_compatible"], default="fake")
    parser.add_argument("--model", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--lang", choices=["de", "en", "es"],
                        help="run the 48 synthetic calls of one language instead of the sample calls")
    parser.add_argument("--only", help="run only one profile's sample calls, or those whose id contains this text")
    parser.add_argument("--write", action="store_true", help="update evaluation/results.md")
    args = parser.parse_args(argv)

    if args.provider == "fake":
        endpoint = ModelEndpoint("fake")
        label = "Fake provider (recorded model answers)"
    elif args.provider == "ollama":
        endpoint = ModelEndpoint("ollama", base_url=args.base_url or "http://localhost:11434/v1",
                                 model=args.model or "qwen3.5:4b", reasoning_effort="none")
        label = f"Ollama, {endpoint.model}"
    else:
        endpoint = ModelEndpoint("openai_compatible", base_url=args.base_url or env("LLM_BASE_URL"),
                                 model=args.model or env("LLM_MODEL"), api_key=env("LLM_API_KEY"),
                                 reasoning_effort=env("LLM_REASONING_EFFORT"))
        label = f"{endpoint.model} at {endpoint.base_url}"

    source = load_set(args.lang) if args.lang else load_fixtures()
    fixtures = [f for f in source.values() if not args.only or args.only == f["profile"] or args.only in f["id"]]
    results = []
    for fixture in fixtures:
        with tempfile.TemporaryDirectory() as folder:
            result = run_one(fixture, endpoint, Path(folder))
        results.append(result)
        print(f"{fixture['id']:<36} {result['state']:<12} {result['call_type'] or '-':<16} "
              f"{result['seconds']:.1f}s", file=sys.stderr)
    summary, rows = score(fixtures, results)
    scope = f", {args.lang} set" if args.lang else ""
    text = report(f"{label}{scope}, {datetime.now(UTC):%Y-%m-%d}", summary, rows)
    print(text)
    if args.write:
        key = args.provider if args.provider == "fake" else f"{args.provider}:{endpoint.model}"
        write_section(f"{key}:{args.lang}" if args.lang else key, text)
    # With recorded answers the checks must never book wrongly nor miss an escalation.
    failed = summary["wrong_bookings"] or summary["escalations_missed"]
    return 0 if args.provider != "fake" or not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
