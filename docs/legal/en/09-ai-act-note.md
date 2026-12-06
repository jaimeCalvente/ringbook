# EU AI Act note (Regulation (EU) 2024/1689)

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN].

## What Ringbook is and is not

- Ringbook does **not** hold a conversation with callers and does not present itself as a person. A person answers the call. What callers hear from Ringbook are fixed texts written by the business in its profile (consent prompt, notice that a call is not recorded, voicemail prompt), read aloud by Twilio's text-to-speech voice, and optionally a text message (booking link, thank-you after a voicemail), which is off by default.
- Every one of these texts says that it is an automated message, in German, English and Spanish. A test fails if a shipped profile has a caller-facing text without that statement.
- AI is used after the call, on the recording: speech-to-text, and a language model that sorts the call and proposes booking details. A person is not shown the model's output as fact: code checks every value against the words said, and a booking is only made when all checks pass; otherwise a member of staff decides. There is no emotion recognition, no biometric identification (the voice is not used to identify anyone) and no scoring of callers or employees.

## Questions

- Art. 50(1) (informing people that they interact with an AI system): not applicable as Ringbook does not interact conversationally; [OPEN: confirm, and whether the synthetic voice reading fixed texts changes this] (Art. 50(2) and 50(4)).
- Classification of the system and of the business's role as deployer; no Annex III use is intended [OPEN: confirm for each profile, in particular employees' calls].
- Art. 4 (AI literacy) for the business's staff [OPEN: training].
- The speech and language model providers' own obligations if a cloud host is allowed (`allowlist` routing, `02-subprocessors.md`) [OPEN].

## The texts

The exact texts of every profile, in each language, are quoted in `05-recording-notice.md`.
