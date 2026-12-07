"""The parts of the legal pack that are facts taken from the profiles, kept in step by a command and a test.

    uv run python -m ringbook.legal --write     rewrite the generated blocks in docs/legal/{de,en,es}/
    uv run python -m ringbook.legal --check     fail if a committed block differs from a fresh render

The documents are written by hand for a lawyer to review. The blocks between `<!-- generated:NAME -->` and
`<!-- /generated:NAME -->` quote what the profiles really say (the texts callers hear, the retention periods, the
hosts that may receive call data), so the documents cannot drift away from the configuration.
"""
from __future__ import annotations

import re
import sys

from .profiles import ROOT, all_profiles

DOCS = ROOT / "docs" / "legal"
LANGS = ("de", "en", "es")
FILES = {
    "02-subprocessors.md": ["routing"],
    "05-recording-notice.md": ["notice"],
    "06-staff-information.md": ["retention"],
    "07-website-privacy.md": ["retention"],
}
WORDS = {
    "profile": {"de": "Profil", "en": "Profile", "es": "Perfil"},
    "mode": {"de": "Aufzeichnung", "en": "Recording", "es": "Grabación"},
    "consent_prompt": {"de": "Einwilligungsansage", "en": "Consent prompt", "es": "Aviso de consentimiento"},
    "declined": {"de": "Ansage bei Ablehnung", "en": "Notice when the caller declines",
                 "es": "Aviso si quien llama rechaza"},
    "voicemail": {"de": "Ansage der Mailbox", "en": "Voicemail prompt", "es": "Aviso del buzón de voz"},
    "booking_sms": {"de": "SMS mit Buchungslink (aus)", "en": "Booking-link text (off)", "es": "SMS con enlace de reserva (desactivado)"},
    "ack_sms": {"de": "SMS nach Mailbox-Nachricht (aus)", "en": "Voicemail thank-you text (off)",
                "es": "SMS tras mensaje de voz (desactivado)"},
    "urgent": {"de": "Notfalltaste (Servicelinie)", "en": "Urgent key (service line)",
               "es": "Tecla de urgencia (línea de servicio)"},
    "audio": {"de": "Aufnahmen", "en": "Recordings", "es": "Grabaciones"},
    "transcripts": {"de": "Transkripte", "en": "Transcripts", "es": "Transcripciones"},
    "records": {"de": "Anrufdatensätze", "en": "Call records", "es": "Registros de llamadas"},
    "jobboard": {"de": "Auftragsbuch", "en": "Job board", "es": "Libro de trabajos"},
    "hours": {"de": "Stunden", "en": "hours", "es": "horas"},
    "days": {"de": "Tage", "en": "days", "es": "días"},
    "routing": {"de": "Verarbeitung durch Modelle", "en": "Model routing", "es": "Procesamiento por modelos"},
    "hosts": {"de": "Server, die Anrufdaten erhalten dürfen", "en": "Hosts that may receive call data",
              "es": "Servidores que pueden recibir datos de llamadas"},
    "local_only": {"de": "nur lokal (Loopback und private Adressen)", "en": "local only (loopback and private addresses)",
                   "es": "solo local (loopback y direcciones privadas)"},
    "allowlist": {"de": "Liste benannter Server", "en": "list of named hosts", "es": "lista de servidores"},
    "none": {"de": "keine", "en": "none", "es": "ninguno"},
    "modes": {
        "consent_first": {"de": "erst nach Einwilligung (Taste 1)", "en": "only after consent (press 1)",
                          "es": "solo con consentimiento (pulsar 1)"},
        "announce": {"de": "nach Hinweis", "en": "after a notice", "es": "tras un aviso"},
        "off": {"de": "keine", "en": "none", "es": "ninguna"},
    },
}


def w(name, lang):
    return WORDS[name][lang]


def quote(text):
    return "> " + " ".join(text.split())


def render_notice(lang):
    lines = []
    for profile in all_profiles().values():
        lines += [f"#### {profile.business_name}", ""]
        lines.append(f"- **{w('mode', lang)}:** {WORDS['modes'][profile.recording.mode][lang]}")
        rows = [("consent_prompt", profile.recording.consent_prompt), ("declined", profile.recording.declined_notice),
                ("voicemail", profile.voicemail.prompt), ("booking_sms", profile.missed_call.sms_text),
                ("ack_sms", profile.missed_call.voicemail_ack_text)]
        if profile.service_line and profile.service_line.urgent_key:
            rows.append(("urgent", profile.service_line.urgent_prompt))
        for key, texts in rows:
            lines += ["", f"**{w(key, lang)}**", "", quote(texts[lang])]
        lines.append("")
    return "\n".join(lines).rstrip()


def render_retention(lang):
    head = [w("profile", lang), w("audio", lang), w("transcripts", lang), w("records", lang), w("jobboard", lang)]
    rows = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for profile in all_profiles().values():
        r = profile.retention
        rows.append(f"| {profile.business_name} | {r.audio_hours} {w('hours', lang)} | {r.transcript_days} {w('days', lang)} | "
                    f"{r.record_days} {w('days', lang)} | {r.jobboard_days} {w('days', lang)} |")
    return "\n".join(rows)


def render_routing(lang):
    head = [w("profile", lang), w("routing", lang), w("hosts", lang)]
    rows = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for profile in all_profiles().values():
        privacy = profile.model_privacy
        hosts = ", ".join(f"`{h}`" for h in privacy.allowed_hosts if h not in {"localhost", "127.0.0.1"})
        if privacy.mode == "local_only":
            mode, hosts = w("local_only", lang), w("none", lang)
        else:
            mode = w("allowlist", lang)
            hosts = hosts or w("none", lang)
        rows.append(f"| {profile.business_name} | {mode} | {hosts} |")
    return "\n".join(rows)


RENDERERS = {"notice": render_notice, "retention": render_retention, "routing": render_routing}


def refresh(text, lang):
    """The document with every generated block replaced by a fresh render."""
    for name, render in RENDERERS.items():
        pattern = re.compile(rf"(<!-- generated:{name} -->)\n(?:.*?\n)?(<!-- /generated:{name} -->)", re.DOTALL)
        text = pattern.sub(lambda m, render=render: m[1] + "\n" + render(lang) + "\n" + m[2], text)
    return text


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    write = "--write" in argv
    stale = []
    for lang in LANGS:
        for name in FILES:
            path = DOCS / lang / name
            current = path.read_text(encoding="utf-8")
            fresh = refresh(current, lang)
            if fresh != current:
                stale.append(str(path.relative_to(ROOT)))
                if write:
                    path.write_text(fresh, encoding="utf-8", newline="\n")
    if stale and not write:
        print("out of date, run: uv run python -m ringbook.legal --write\n  " + "\n  ".join(stale), file=sys.stderr)
        return 1
    print(f"{len(stale)} file(s) rewritten" if write else "legal pack is up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
