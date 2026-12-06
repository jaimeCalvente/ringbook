"""The legal pack: complete in three languages, marked as a draft, and its facts match the code and the profiles."""
import re

import pytest

from ringbook import legal, tom
from ringbook.profiles import ROOT, all_profiles

DOCS = ROOT / "docs" / "legal"
NAMES = ["01-avv.md", "02-subprocessors.md", "03-tom.md", "04-dpia.md", "05-recording-notice.md",
         "06-staff-information.md", "07-website-privacy.md", "08-dsar-procedure.md", "09-ai-act-note.md"]
MARKERS = {"de": "[OFFEN]", "en": "[OPEN]", "es": "[ABIERTO]"}
DRAFT = {"de": "ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt",
         "en": "DRAFT for review by a lawyer", "es": "BORRADOR para revisión por un abogado"}


def read(lang, name):
    return (DOCS / lang / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("lang", ["de", "en", "es"])
@pytest.mark.parametrize("name", NAMES)
def test_every_document_exists_in_each_language_marked_as_a_draft_with_its_open_questions(lang, name):
    text = read(lang, name)
    assert DRAFT[lang] in "\n".join(text.splitlines()[:6])
    assert MARKERS[lang] in text
    for other, marker in MARKERS.items():
        if other != lang:
            assert marker not in text, (lang, name, marker)


def test_the_index_lists_every_document():
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    assert "DRAFT for review by a lawyer" in index
    assert all(name in index for name in NAMES)


def test_the_technical_measures_are_exactly_what_the_code_and_profiles_render():
    for lang in tom.LANGS:
        assert read(lang, "03-tom.md") == tom.render(lang), f"run: uv run python -m ringbook.tom --write ({lang})"
    assert tom.main(["--check"]) == 0


def test_the_generated_blocks_match_the_profiles():
    for lang in legal.LANGS:
        for name in legal.FILES:
            text = read(lang, name)
            assert legal.refresh(text, lang) == text, f"run: uv run python -m ringbook.legal --write ({lang}/{name})"
    assert legal.main(["--check"]) == 0


@pytest.mark.parametrize("lang", ["de", "en", "es"])
def test_the_notice_document_quotes_the_real_profile_texts(lang):
    text = " ".join(read(lang, "05-recording-notice.md").split())
    for profile in all_profiles().values():
        for texts in (profile.recording.consent_prompt, profile.recording.declined_notice, profile.voicemail.prompt,
                      profile.missed_call.sms_text, profile.missed_call.voicemail_ack_text):
            assert "> " + " ".join(texts[lang].split()) in text, (profile.id, lang, texts[lang][:40])


@pytest.mark.parametrize("lang", ["de", "en", "es"])
def test_the_retention_and_routing_tables_carry_every_profiles_numbers_and_hosts(lang):
    staff, subs = read(lang, "06-staff-information.md"), read(lang, "02-subprocessors.md")
    for profile in all_profiles().values():
        r = profile.retention
        row = next(line for line in staff.splitlines() if line.startswith(f"| {profile.business_name} |"))
        for n in (r.audio_hours, r.transcript_days, r.record_days, r.jobboard_days):
            assert f"| {n} " in row
        if profile.model_privacy.mode == "allowlist":
            for host in profile.model_privacy.allowed_hosts:
                if host not in {"localhost", "127.0.0.1"}:
                    assert f"`{host}`" in subs


def test_the_dpia_states_the_dental_profiles_real_retention_and_routing():
    dental = all_profiles()["dental-clinic-valencia"]
    en, de, es = (read(lang, "04-dpia.md") for lang in ("en", "de", "es"))
    r = dental.retention
    assert f"{r.audio_hours} hours, transcripts {r.transcript_days} days and call records {r.record_days} days" in en
    assert f"{r.audio_hours} Stunden, Transkripte {r.transcript_days} Tage und Anrufdatensätze {r.record_days} Tage" in de
    assert f"{r.audio_hours} horas, transcripciones {r.transcript_days} días y registros de llamadas {r.record_days} días" in es
    assert dental.model_privacy.mode == "local_only" and dental.recording.mode == "consent_first"
    assert "§203 StGB" in en and "LOPDGDD" in es and "Art. 9" in de


def test_the_tom_numbers_come_from_the_code():
    from ringbook import app
    from ringbook.users import LOCKOUT_FAILURES, SCRYPT

    facts = tom.facts()
    assert facts["scrypt_n"] == SCRYPT["n"] and facts["lock_failures"] == LOCKOUT_FAILURES
    assert facts["session_hours"] == app.SESSION_SECONDS // 3600 and facts["keep_days"] == 30
    assert f"n={SCRYPT['n']}" in tom.render("en") and f"{facts['keep_days']} Tage" in tom.render("de")


def test_documents_point_only_at_files_that_exist():
    for lang in ("de", "en", "es"):
        for name in NAMES:
            for ref in re.findall(r"`(0\d-[a-z-]+\.md)`", read(lang, name)):
                assert (DOCS / lang / ref).exists(), (lang, name, ref)
    for ref in re.findall(r"`(docs/[a-z/.-]+\.md)`", " ".join(read("en", n) for n in NAMES)):
        assert (ROOT / ref).exists(), ref
