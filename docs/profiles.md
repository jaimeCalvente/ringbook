# Writing a business profile

A profile is one YAML file in `profiles/` that holds everything specific to one business. Ringbook loads it at start-up (`RINGBOOK_PROFILE=<file name without .yaml>` or a path) and refuses to start if anything in it is inconsistent, with a message that says what is wrong. The four examples are the best starting point: copy the one closest to the new business and change it.

## The parts of a profile

```yaml
id: appliance-repair-berlin        # lower case, digits and dashes
business_name: Kühn Hausgeräteservice
business_kind: appliance repair    # shown to the model and in the desk
languages: [de]                    # de, es or en; the first is used for notices
timezone: Europe/Berlin            # dates are worked out in this zone
phone_region: DE                   # how numbers without +49 are read
address_countries: [DE]            # where caller addresses may be; default: phone_region
opening_hours:
  mon: ["08:00-18:00"]
  fri: ["08:00-16:00"]             # days left out are closed
```

Opening hours take one or more ranges per day (`["09:30-14:00", "16:00-20:00"]` for a clinic with a lunch break). The date check refuses appointments on closed days and outside these hours, so keep them accurate.

Public holidays are computed for any year by the [`holidays`](https://pypi.org/project/holidays/) package from `public_holidays` (country and state or region: `DE/BE`, `DE/HH`, `ES/VC`, `GB/ENG`). `closures` is only for what the package does not know: the business's own closed days and city-local holidays (for example San Vicente Mártir in Valencia, 22 January). A closure is either a single `date` or a `start` and `end` (both included), with an optional `reason` shown to staff, and it wins over the package's name. A booking on a closed date is not made; it goes to the inbox with the reason. Closures are fixed dates, so check and extend them every year.

```yaml
public_holidays: {country: DE, subdiv: BE}
closures:
  - {date: 2026-12-24, reason: Heiligabend}
  - {start: 2027-03-18, end: 2027-03-19, reason: Fallas}
```

The check reads times to the minute in German, English and Spanish ("halb zehn", "quarter past ten", "a las diez y media" are 9:30, 10:15 and 10:30; "viertel zehn" is ambiguous and goes to staff). A part of the day on its own ("morgens", "in the morning", "por la mañana") never becomes an exact time: it can back a booking window of at least two hours inside that part of the day, or just the date, otherwise the call goes to staff.

### Recording

```yaml
recording:
  mode: consent_first              # consent_first (default), announce or off
  consent_style: press_to_record   # or press_to_decline (press 2 to refuse, otherwise record)
  consent_prompt:
    de: "Wir möchten dieses Gespräch aufzeichnen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. ..."
    en: "..."
    es: "..."
  declined_notice:                 # said when the call goes on without recording
    de: "In Ordnung, dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt."
voicemail:                         # played when nobody answers; the message is processed like a call
  enabled: true
  max_seconds: 120
  prompt:
    de: "Leider ist gerade niemand erreichbar. Bitte sprechen Sie nach dem Signalton ..."
```

`consent_first` needs a `consent_prompt` and a `declined_notice` in every language of the profile; `announce` needs an `announcement`; `voicemail.prompt` is needed in every language unless `voicemail.enabled` is false. Write each text in German, English and Spanish: they are played with `<Say language="...">` for the call's language, and the wording is for a lawyer to settle, which is why it lives here and not in code. `notifications.sms_to` (staff mobile numbers) adds SMS alerts, and `missed_call` configures the optional booking-link SMS to a caller nobody answered (off by default). See [telephony.md](telephony.md) for what each mode does and [gdpr.md](gdpr.md) for which to choose.

### Languages

Staff and callers use German, English and Spanish, so a profile is trilingual:

- `languages` lists what the business hears on the phone, first the main one (`[de, en, es]`). With more than one language the speech model detects each call's language.
- Every call type, field and choice option has `labels: {de: ..., en: ..., es: ...}`: the name staff see in their own language. A missing language fails at start-up.
- Every caller-facing text an enabled feature uses (`recording.consent_prompt`, `declined_notice` or `announcement`, `voicemail.prompt`, `missed_call.sms_text` and `voicemail_ack_text`) is required in de, en and es.
- A choice option's `keywords` hold the synonyms in all languages, so "Haarschnitt", "haircut" and "corte de pelo" all mean the same service. The option's `value` is language-independent and is what the booking stores.
- Alert recipients: `notifications.email_to` and `sms_to` take an address or number (alerts in the profile's first language) or `{address: ..., language: de|en|es}`. `notifications.booking_alerts: true` also tells them about every booking made on its own.

### Call types and booking

```yaml
call_types:
  new_booking:
    description: The caller wants a technician to visit for a repair that is not yet booked, and a visit date is discussed.
    extract: true
  reschedule:
    description: The caller wants to move an appointment that already exists to another date or time.
  spam:
    description: Sales calls, recorded advertising, wrong numbers and silent calls.
    ignore: true
book_on: [new_booking]
```

- The `description` is what the classifier reads. Write it the way you would explain the type to a new receptionist, and make the types not overlap. It can be in any language.
- `book_on` lists the types that may create a booking. They need a confirmation from both sides on the call.
- `extract: true` on a type that does not book (a law firm's `new_enquiry`) collects the details for staff without booking.
- `ignore: true` marks spam: audio and transcript are deleted at once.
- Every other type only alerts staff, and nothing is extracted from it. Ringbook adds an `other` type itself for calls that fit nothing.
- `book_on: []` is valid: every call goes to staff.

### Fields

```yaml
fields:
  - name: name
    type: text
    description: The customer's full name, or at least the surname.
    required: true
  - name: phone
    type: phone
    description: A phone number the customer wants to be reached on.
    required: true
    caller_id_fallback: true
  - name: appliance
    type: choice
    description: The kind of appliance that needs work.
    required: true
    options:
      - value: washing_machine
        label: Waschmaschine
        keywords: [waschmaschine, waschvollautomat]
  - name: appointment
    type: date_window
    description: The agreed visit date and, if given, the time or time window.
    required: true
```

| Type | What the check requires |
| --- | --- |
| `text` | Every word of the value is in the quote. |
| `address` | The same, and a house number; a German house number said unit first ("ein und 40") must appear as 41. Then the address service must find exactly this street, house number and (when said) postcode in one place, in `address_countries` (default: the `phone_region` country). Otherwise the call goes to staff with the closest match; Ringbook never corrects an address. |
| `phone` | Parses as a phone number for `phone_region` and matches the digits in the quote. With `caller_id_fallback`, a number that was not said is taken from caller ID and marked so. |
| `money` | The amount is a number in the quote. The currency follows the region. |
| `choice` | One of the `options`, and the quote contains one of that option's `keywords` (a keyword also matches longer words that start with it, so `waschmaschine` matches `Waschmaschinen`). |
| `date_window` | A future date inside opening hours that agrees with the weekday, "tomorrow", day and month or time in the quote. |

A profile that books (non-empty `book_on`) must have required fields called `name` (text), `phone` (phone) and `appointment` (date_window). Other fields go into the booking's details. A required field that is missing or fails its check sends the call to staff; an optional one that fails is left blank with a note. Only make a field required if a booking is useless without it.

### Destination, alerts, retention and spam

```yaml
destination:
  type: builtin                    # or webhook, with webhook_url and RINGBOOK_WEBHOOK_SECRET
  default_duration_minutes: 120    # used when only a start time was agreed
notifications:
  email_to: [disposition@example.test]
  chat_webhook: true               # needs RINGBOOK_CHAT_WEBHOOK_URL
retention:
  audio_hours: 72
  transcript_days: 30
  record_days: 180
  jobboard_days: 365               # built-in job board only; default 365
spam:
  min_duration_seconds: 8
  blocked_numbers: ["+49 30 9999 0999"]
telephony:
  staff_numbers: ["+49 30 9999 0101"]
model_privacy:
  mode: local_only                 # or allowlist with allowed_hosts
```

Keep retention as short as the business can manage: recordings for a few days at most, transcripts for weeks, call records for months. Transcripts cannot be kept longer than the call records. Secrets (webhook secrets, SMTP passwords, chat webhook URLs) belong in the environment, not in the profile.

## Testing a new profile

1. Start Ringbook with the profile; a mistake stops it with a message naming the field.
2. Write two or three sample calls for it in `fixtures/calls/` (copy an existing one: transcript, the answers a careful model would give, the expected outcome and fields).
3. Run `uv run python -m ringbook.evaluate --provider fake --only <profile id>`, then the same with `--provider ollama` to see how a real model does with your call type descriptions.
4. Adjust the descriptions and field descriptions until the local model's answers are right, without loosening the checks.
