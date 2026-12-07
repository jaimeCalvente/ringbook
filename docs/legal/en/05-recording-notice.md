# Recording notice and consent wording: notes

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN].

## What Ringbook does

- Default (`consent_first`): the caller hears an automated message and agrees by pressing 1. Any other key, or staying silent, connects the call **without** recording; the caller hears a short notice that the call will not be recorded; staff get an inbox note ("Caller objected to recording" or "did not agree"). A profile can choose `press_to_decline` instead (pressing 2 refuses, anything else records) [OPEN: whether this style is acceptable].
- `announce` (a notice, then recording) exists but no shipped profile uses it, because Ringbook cannot hear an objection spoken to staff.
- The recording is two-channel; the employee's side is recorded too (`06-staff-information.md`).
- All wording is in the profile, per language (German, English, Spanish); the first prompt is played in the language of the caller's country code if the profile offers it, otherwise in the profile's first language.
- Every text says it is an automated message (tested).

## Germany: §201 StGB

§201 StGB protects the confidentiality of the spoken word; recording needs the consent of the speakers. Facts about the design: consent is requested before any recording starts; the recording starts after answer, on the staff leg; a refusal is honoured. Questions: [OPEN] is a key press after the automated notice sufficient consent for the caller; [OPEN] how is the consent of the employee who answers to be obtained and documented; [OPEN] must the notice name the purposes and the controller in the first layer, and in which form (Art. 13 GDPR); [OPEN] is it permissible that silence leads to "no recording" and may the reverse (`press_to_decline`) be used; [OPEN] voicemail: does the prompt need to say that the message is recorded (it says that the message is saved and passed on).

## Spain: AEPD

The AEPD's guidance on information (layers: a short first message and fuller information elsewhere) and on recording calls is the reference. Facts: the first message names the business, says the call would be recorded and that the caller can decline, and the privacy text (`07-website-privacy.md`) gives the second layer. Questions: [OPEN] wording for the first layer in Spanish; [OPEN] is consent by key press valid for health-related calls of the dental clinic; [OPEN] retention information; [OPEN] rights of employees in Spain.

## The texts the profiles use today

These blocks are generated from the profiles (`python -m ringbook.legal --write`) and a test checks that they match.

<!-- generated:notice -->
#### Kühn Hausgeräteservice

- **Recording:** only after consent (press 1)

**Consent prompt**

> Welcome to Kühn Hausgeräteservice. This is an automated message. We would like to record this call so that we note your request correctly. If you agree, please press 1 now. If you do not want to be recorded, stay on the line and we will connect you without recording.

**Notice when the caller declines**

> Automated message: this call will not be recorded. We are connecting you now.

**Voicemail prompt**

> This is an automated message. Sorry, nobody is available right now. After the tone, please say your name, your phone number and what you need. Your message will be saved and passed on to Kühn Hausgeräteservice, and we will call you back.

**Booking-link text (off)**

> Automated message from Kühn Hausgeräteservice: we missed your call. You can book an appointment online here:

**Voicemail thank-you text (off)**

> Automated message from Kühn Hausgeräteservice: thank you for your message, we will call you back.

#### Clínica Dental Marqués Soler

- **Recording:** only after consent (press 1)

**Consent prompt**

> Welcome to Clínica Dental Marqués Soler. This is an automated message. We would like to record this call so that we note your request correctly. If you agree, please press 1 now. If you do not want to be recorded, stay on the line and we will connect you without recording.

**Notice when the caller declines**

> Automated message: this call will not be recorded. We are connecting you now.

**Voicemail prompt**

> This is an automated message. Sorry, nobody is available right now. After the tone, please say your name, your phone number and what you need. Your message will be saved and passed on to Clínica Dental Marqués Soler, and we will call you back.

**Booking-link text (off)**

> Automated message from Clínica Dental Marqués Soler: we missed your call. You can book an appointment online here:

**Voicemail thank-you text (off)**

> Automated message from Clínica Dental Marqués Soler: thank you for your message, we will call you back.

#### Whitlock Hair

- **Recording:** only after consent (press 1)

**Consent prompt**

> Welcome to Whitlock Hair. This is an automated message. We would like to record this call so that we note your request correctly. If you agree, please press 1 now. If you do not want to be recorded, stay on the line and we will connect you without recording.

**Notice when the caller declines**

> Automated message: this call will not be recorded. We are connecting you now.

**Voicemail prompt**

> This is an automated message. Sorry, nobody is available right now. After the tone, please say your name, your phone number and what you need. Your message will be saved and passed on to Whitlock Hair, and we will call you back.

**Booking-link text (off)**

> Automated message from Whitlock Hair: we missed your call. You can book an appointment online here:

**Voicemail thank-you text (off)**

> Automated message from Whitlock Hair: thank you for your message, we will call you back.

#### Kanzlei Albers Voss

- **Recording:** only after consent (press 1)

**Consent prompt**

> Welcome to Kanzlei Albers Voss. This is an automated message. We would like to record this call so that we note your request correctly. If you agree, please press 1 now. If you do not want to be recorded, stay on the line and we will connect you without recording.

**Notice when the caller declines**

> Automated message: this call will not be recorded. We are connecting you now.

**Voicemail prompt**

> This is an automated message. Sorry, nobody is available right now. After the tone, please say your name, your phone number and what you need. Your message will be saved and passed on to Kanzlei Albers Voss, and we will call you back.

**Booking-link text (off)**

> Automated message from Kanzlei Albers Voss: we missed your call. You can book an appointment online here:

**Voicemail thank-you text (off)**

> Automated message from Kanzlei Albers Voss: thank you for your message, we will call you back.

#### Hollweg Verpackungsmaschinen

- **Recording:** only after consent (press 1)

**Consent prompt**

> Welcome to Hollweg packaging machine service. This is an automated message. If anyone is hurt or there is a fire, please hang up and call the emergency number 112 first. We would like to record this call so that we note your report correctly. If you agree, please press 1 now. If not, just stay on the line.

**Notice when the caller declines**

> Automated message: this call will not be recorded. We are connecting you now.

**Voicemail prompt**

> This is an automated message. Sorry, nobody is available right now. If anyone is hurt or there is a fire, please call the emergency number 112 first. After the tone, please say your name, your company, your customer number, the machine's serial number, the fault code and whether production has stopped. Your message will be saved and passed to the on-call engineer.

**Booking-link text (off)**

> Automated message from Hollweg service: we missed your call. You can report a fault here:

**Voicemail thank-you text (off)**

> Automated message from Hollweg service: thank you for your report, it has gone to the on-call engineer.

**Urgent key (service line)**

> If production has stopped or safety is at risk, press 9 now. Otherwise, stay on the line.
<!-- /generated:notice -->
