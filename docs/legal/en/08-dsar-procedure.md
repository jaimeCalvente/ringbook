# Procedure: access and erasure requests (Art. 15 to 20 GDPR)

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN].

## Steps

1. **Receive and log** the request (who, when, which right) [OPEN: who is responsible]. Answer within one month (Art. 12(3)) [OPEN: extension].
2. **Check identity** [OPEN: how; for example a call back to the number that is asked about]. Ringbook identifies data only by phone number, so the requester has to name it.
3. **Staff desk, Privacy** (admin role): enter the number.
4. **Access / portability:** *Export as JSON* (optionally with recordings). The file is the answer to Art. 15 and 20 and is written to the audit log.
5. **Erasure:** *Delete*, after confirming. Tick *Also delete job board bookings* only if there is no reason left to keep them (invoices, guarantees, tax) [OPEN: the business's retention duties].
6. **Reply** to the requester, with the file or the confirmation, and note the date. Keep the request log for [OPEN: period] without the data itself.

## What a request covers

A request for one phone number finds every call where the number was the caller's or the contact number the caller gave. It covers:

- calls, including callback items for missed calls, voicemails (recording and transcript), notes that a caller declined recording, and calls ignored as spam (only time, length and number are held);
- recordings, transcripts, classification, extracted details, summaries, language, the history of states, who changed what;
- alerts and delivery logs for those calls (the alerts never held the number or transcript text);
- the job board customer, bookings and private notes, including a customer stored under another number than the one called from (found through the bookings of the matched calls);
- unfinished calls waiting in the Twilio queue.

Export contains all of that. Erasure removes it, with the recording files, and writes an audit entry that holds only a keyed hash of the number (so the deletion can be shown later without keeping the number). Bookings stay unless the box is ticked.

## What it does not cover

- **Backups.** Deleted data can remain in backups for up to 30 days by default. Keep a list of erasure requests received in that period (date and number, outside Ringbook) and repeat them after any restore before the service takes calls again (`docs/operations.md`).
- **Twilio.** Recordings are deleted at Twilio after Ringbook has them (default); call logs at Twilio follow Twilio's own retention [OPEN: Twilio console settings and data processing addendum].
- **Audit log.** Entries about earlier access to a deleted call keep the call id and field names, no personal data; entries about the deletion keep the hash.
- **Email and chat.** Alerts sent to staff contain the reason and a link only, never the number or transcript text.
- **Other systems.** Bookings sent to a webhook destination are held by that system [OPEN: the business's CRM].
- **Staff accounts.** Employees' requests about their own account data: ask the admin to delete the account (`python -m ringbook.users delete`); their voice in recordings is found by number only [OPEN].

## Objection and restriction

A caller can refuse recording at the start of every call. Staff can dismiss a call so it is not processed further. Withdrawal of consent after the call: treat as an erasure request for the recording [OPEN].
