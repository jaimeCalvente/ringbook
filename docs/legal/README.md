# Legal pack (drafts for a lawyer)

**DRAFT for review by a lawyer. Nothing here is legal advice and nothing goes live with a pilot business before a lawyer has signed it off.**

Each document exists in German (`de/`), English (`en/`) and Spanish (`es/`). They state facts about what Ringbook does and how a pilot is set up. Questions only a lawyer or the business can answer are marked `[OFFEN]` (German), `[OPEN]` (English) or `[ABIERTO]` (Spanish): fill them in or answer them before use.

| File | What it is |
| --- | --- |
| `01-avv.md` | Data processing agreement (Art. 28 GDPR), a template |
| `02-subprocessors.md` | Sub-processors: Twilio, hosting, backup storage, and the speech/language model provider only under `allowlist` routing |
| `03-tom.md` | Technical and organisational measures (Art. 32). **Generated** by `uv run python -m ringbook.tom --write` from the code and the profiles |
| `04-dpia.md` | Data protection impact assessment (Art. 35) for call recording with automated extraction, with a separate section for health data (the dental profile) |
| `05-recording-notice.md` | Notes on the recording notice and consent wording (§201 StGB, AEPD), quoting the real profile texts |
| `06-staff-information.md` | Information sheet for employees: their side of the calls is recorded too |
| `07-website-privacy.md` | Privacy text for the business's website |
| `08-dsar-procedure.md` | Procedure for access and erasure requests with the existing tooling |
| `09-ai-act-note.md` | EU AI Act note: Ringbook does not talk to callers as an AI |

Blocks between `<!-- generated:NAME -->` markers (the profile texts, retention periods and model hosts) are written by `uv run python -m ringbook.legal --write`. Tests fail when a committed block, or `03-tom.md`, differs from a fresh render, and when a quoted text no longer matches its profile. After changing a profile, run both commands and commit the result.

Placeholders in square brackets (`[Business]`, `[date]`) are for the business to fill in.
