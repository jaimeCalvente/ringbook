"""Run the labelled sample calls through the real pipeline and score the result.

    uv run python -m ringbook.evaluate --provider fake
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
from .evidence import normalise
from .fixtures import call_kwargs, load_fixtures
from .notify import Notifier
from .pipeline import Pipeline, Services, ingest
from .profiles import ROOT, load_profile
from .router import ChatClient, FakeChat, HostPolicy
from .speech import FakeSpeech
from .store import connect, migrate, now_iso

RESULTS = ROOT / "evaluation" / "results.md"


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
    services = Services(settings=settings, profile=profile, vault=Vault(settings.encryption_keys), llm=llm,
                        stt=FakeSpeech(fixtures), destination=JobBoard(settings.db_path),
                        notifier=Notifier(settings, profile), policy=policy)
    with connect(settings.db_path, write=True) as conn:
        for customer in fixture["setup"]["customers"]:
            conn.execute("INSERT INTO jb_customers (name, phone, address, created_at) VALUES (?, ?, ?, ?)",
                         (customer["name"], customer["phone"], customer["address"], now_iso()))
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
    return {"id": fixture["id"], "state": call.state, "call_type": call.call_type, "accepted": accepted,
            "reasons": json.loads(call.reasons), "customers": customers, "seconds": seconds}


def score(fixtures, results):
    rows = []
    type_total = type_right = outcome_right = field_total = field_right = 0
    wrong_bookings = missed = duplicates = staff = 0
    for fixture, result in zip(fixtures, results, strict=True):
        expected = fixture["expected"]
        type_ok = expected["call_type"] is None or result["call_type"] == expected["call_type"]
        if expected["call_type"] is not None:
            type_total += 1
            type_right += type_ok
        outcome_ok = result["state"] == expected["outcome"]
        outcome_right += outcome_ok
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
        rows.append((fixture["id"], expected["outcome"], result["state"], expected["call_type"] or "-",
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
    }
    return summary, rows


def ratio(pair):
    right, total = pair
    return f"{right}/{total} ({100 * right / total:.0f}%)" if total else "n/a"


def report(label, summary, rows):
    lines = [
        f"### {label}",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Call type accuracy | {ratio(summary['call_type_accuracy'])} |",
        f"| Outcome accuracy (booked, needs staff, ignored) | {ratio(summary['outcome_accuracy'])} |",
        f"| Field accuracy (accepted value matches the label) | {ratio(summary['field_accuracy'])} |",
        f"| Bookings created that should not have been | {summary['wrong_bookings']} |",
        f"| Bookings missed (sent to staff instead) | {summary['missed_bookings']} |",
        f"| Duplicate customers created | {summary['duplicate_customers']} |",
        f"| Needs-staff rate | {ratio(summary['needs_staff_rate'])} |",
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

    fixtures = [f for f in load_fixtures().values()
                if not args.only or args.only == f["profile"] or args.only in f["id"]]
    results = []
    for fixture in fixtures:
        with tempfile.TemporaryDirectory() as folder:
            result = run_one(fixture, endpoint, Path(folder))
        results.append(result)
        print(f"{fixture['id']:<36} {result['state']:<12} {result['call_type'] or '-':<16} "
              f"{result['seconds']:.1f}s", file=sys.stderr)
    summary, rows = score(fixtures, results)
    text = report(f"{label}, {datetime.now(UTC):%Y-%m-%d}", summary, rows)
    print(text)
    if args.write:
        write_section(args.provider if args.provider == "fake" else f"{args.provider}:{endpoint.model}", text)
    return 0 if args.provider != "fake" or summary["wrong_bookings"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
