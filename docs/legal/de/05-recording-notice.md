# Hinweis und Einwilligung zur Aufzeichnung: Anmerkungen

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert.

## Was Ringbook tut

- Standard (`consent_first`): Der Anrufer hört eine automatische Ansage und stimmt durch Drücken der 1 zu. Jede andere Taste oder Schweigen verbindet den Anruf **ohne** Aufzeichnung; der Anrufer hört einen kurzen Hinweis, dass nicht aufgezeichnet wird; das Personal erhält einen Posteingangs-Hinweis („Anrufer widersprach der Aufzeichnung“ oder „hat nicht zugestimmt“). Ein Profil kann stattdessen `press_to_decline` wählen (Taste 2 lehnt ab, alles andere zeichnet auf) [OFFEN: ob dieser Stil zulässig ist].
- `announce` (Hinweis, dann Aufzeichnung) gibt es, aber kein mitgeliefertes Profil nutzt es, weil Ringbook einen gegenüber dem Personal gesprochenen Widerspruch nicht hören kann.
- Die Aufnahme ist zweikanalig; die Seite der Beschäftigten wird mit aufgezeichnet (`06-staff-information.md`).
- Der gesamte Wortlaut steht im Profil, je Sprache (Deutsch, Englisch, Spanisch); die erste Ansage wird in der Sprache der Landesvorwahl des Anrufers gespielt, wenn das Profil sie anbietet, sonst in der ersten Sprache des Profils.
- Jeder Text sagt, dass er eine automatische Ansage ist (getestet).

## Deutschland: §201 StGB

§201 StGB schützt die Vertraulichkeit des Wortes; die Aufzeichnung braucht die Einwilligung der Sprechenden. Tatsachen zur Gestaltung: Die Einwilligung wird erfragt, bevor irgendetwas aufgezeichnet wird; die Aufzeichnung beginnt nach der Annahme auf dem Weg zum Personal; eine Ablehnung wird beachtet. Fragen: [OFFEN] genügt ein Tastendruck nach der automatischen Ansage als Einwilligung des Anrufers; [OFFEN] wie wird die Einwilligung der annehmenden Beschäftigten eingeholt und dokumentiert; [OFFEN] muss der Hinweis in der ersten Ebene Zwecke und Verantwortlichen nennen, und in welcher Form (Art. 13 DSGVO); [OFFEN] ist es zulässig, dass Schweigen zu „keine Aufzeichnung“ führt, und darf umgekehrt `press_to_decline` genutzt werden; [OFFEN] Mailbox: muss die Ansage sagen, dass die Nachricht aufgezeichnet wird (sie sagt, dass die Nachricht gespeichert und weitergegeben wird).

## Spanien: AEPD

Maßgeblich sind die Hinweise der AEPD zur Information (Ebenen: eine kurze erste Meldung und ausführlichere Informationen an anderer Stelle) und zur Aufzeichnung von Anrufen. Tatsachen: Die erste Meldung nennt den Betrieb, sagt, dass der Anruf aufgezeichnet würde und dass der Anrufer ablehnen kann; der Datenschutztext (`07-website-privacy.md`) bildet die zweite Ebene. Fragen: [OFFEN] Wortlaut der ersten Ebene auf Spanisch; [OFFEN] ist die Einwilligung per Tastendruck bei gesundheitsbezogenen Anrufen der Zahnarztpraxis wirksam; [OFFEN] Information zur Aufbewahrung; [OFFEN] Rechte der Beschäftigten in Spanien.

## Die Texte, die die Profile heute verwenden

Diese Blöcke werden aus den Profilen erzeugt (`python -m ringbook.legal --write`); ein Test prüft, dass sie übereinstimmen.

<!-- generated:notice -->
#### Kühn Hausgeräteservice

- **Aufzeichnung:** erst nach Einwilligung (Taste 1)

**Einwilligungsansage**

> Willkommen bei Kühn Hausgeräteservice. Dies ist eine automatische Ansage. Wir möchten dieses Gespräch aufzeichnen, damit wir Ihr Anliegen richtig erfassen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. Wenn Sie nicht aufgezeichnet werden möchten, bleiben Sie einfach dran, wir verbinden Sie dann ohne Aufzeichnung.

**Ansage bei Ablehnung**

> Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt.

**Ansage der Mailbox**

> Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar. Bitte sprechen Sie nach dem Signalton Ihren Namen, Ihre Telefonnummer und Ihr Anliegen auf. Ihre Nachricht wird gespeichert und an Kühn Hausgeräteservice weitergegeben, wir rufen Sie zurück.

**SMS mit Buchungslink (aus)**

> Automatische Nachricht von Kühn Hausgeräteservice: Wir haben Ihren Anruf verpasst. Hier können Sie online einen Termin buchen:

**SMS nach Mailbox-Nachricht (aus)**

> Automatische Nachricht von Kühn Hausgeräteservice: Danke für Ihre Nachricht, wir rufen Sie zurück.

#### Clínica Dental Marqués Soler

- **Aufzeichnung:** erst nach Einwilligung (Taste 1)

**Einwilligungsansage**

> Willkommen bei Clínica Dental Marqués Soler. Dies ist eine automatische Ansage. Wir möchten dieses Gespräch aufzeichnen, damit wir Ihr Anliegen richtig erfassen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. Wenn Sie nicht aufgezeichnet werden möchten, bleiben Sie einfach dran, wir verbinden Sie dann ohne Aufzeichnung.

**Ansage bei Ablehnung**

> Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt.

**Ansage der Mailbox**

> Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar. Bitte sprechen Sie nach dem Signalton Ihren Namen, Ihre Telefonnummer und Ihr Anliegen auf. Ihre Nachricht wird gespeichert und an Clínica Dental Marqués Soler weitergegeben, wir rufen Sie zurück.

**SMS mit Buchungslink (aus)**

> Automatische Nachricht von Clínica Dental Marqués Soler: Wir haben Ihren Anruf verpasst. Hier können Sie online einen Termin buchen:

**SMS nach Mailbox-Nachricht (aus)**

> Automatische Nachricht von Clínica Dental Marqués Soler: Danke für Ihre Nachricht, wir rufen Sie zurück.

#### Whitlock Hair

- **Aufzeichnung:** erst nach Einwilligung (Taste 1)

**Einwilligungsansage**

> Willkommen bei Whitlock Hair. Dies ist eine automatische Ansage. Wir möchten dieses Gespräch aufzeichnen, damit wir Ihr Anliegen richtig erfassen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. Wenn Sie nicht aufgezeichnet werden möchten, bleiben Sie einfach dran, wir verbinden Sie dann ohne Aufzeichnung.

**Ansage bei Ablehnung**

> Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt.

**Ansage der Mailbox**

> Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar. Bitte sprechen Sie nach dem Signalton Ihren Namen, Ihre Telefonnummer und Ihr Anliegen auf. Ihre Nachricht wird gespeichert und an Whitlock Hair weitergegeben, wir rufen Sie zurück.

**SMS mit Buchungslink (aus)**

> Automatische Nachricht von Whitlock Hair: Wir haben Ihren Anruf verpasst. Hier können Sie online einen Termin buchen:

**SMS nach Mailbox-Nachricht (aus)**

> Automatische Nachricht von Whitlock Hair: Danke für Ihre Nachricht, wir rufen Sie zurück.

#### Kanzlei Albers Voss

- **Aufzeichnung:** erst nach Einwilligung (Taste 1)

**Einwilligungsansage**

> Willkommen bei Kanzlei Albers Voss. Dies ist eine automatische Ansage. Wir möchten dieses Gespräch aufzeichnen, damit wir Ihr Anliegen richtig erfassen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. Wenn Sie nicht aufgezeichnet werden möchten, bleiben Sie einfach dran, wir verbinden Sie dann ohne Aufzeichnung.

**Ansage bei Ablehnung**

> Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt.

**Ansage der Mailbox**

> Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar. Bitte sprechen Sie nach dem Signalton Ihren Namen, Ihre Telefonnummer und Ihr Anliegen auf. Ihre Nachricht wird gespeichert und an Kanzlei Albers Voss weitergegeben, wir rufen Sie zurück.

**SMS mit Buchungslink (aus)**

> Automatische Nachricht von Kanzlei Albers Voss: Wir haben Ihren Anruf verpasst. Hier können Sie online einen Termin buchen:

**SMS nach Mailbox-Nachricht (aus)**

> Automatische Nachricht von Kanzlei Albers Voss: Danke für Ihre Nachricht, wir rufen Sie zurück.

#### Hollweg Verpackungsmaschinen

- **Aufzeichnung:** erst nach Einwilligung (Taste 1)

**Einwilligungsansage**

> Willkommen beim Service von Hollweg Verpackungsmaschinen. Dies ist eine automatische Ansage. Wenn Menschen verletzt sind oder es brennt, legen Sie bitte auf und rufen Sie zuerst den Notruf 112. Wir möchten dieses Gespräch aufzeichnen, damit wir Ihre Störungsmeldung richtig erfassen. Wenn Sie einverstanden sind, drücken Sie bitte jetzt die 1. Wenn nicht, bleiben Sie einfach dran.

**Ansage bei Ablehnung**

> Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet. Wir verbinden Sie jetzt.

**Ansage der Mailbox**

> Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar. Wenn Menschen verletzt sind oder es brennt, rufen Sie bitte zuerst den Notruf 112. Bitte nennen Sie nach dem Signalton Ihren Namen, Ihre Firma, Ihre Kundennummer, die Seriennummer der Maschine, den Fehlercode und ob die Produktion steht. Ihre Nachricht wird gespeichert und an die Rufbereitschaft weitergegeben.

**SMS mit Buchungslink (aus)**

> Automatische Nachricht von Hollweg Service: Wir haben Ihren Anruf verpasst. Hier können Sie eine Meldung aufgeben:

**SMS nach Mailbox-Nachricht (aus)**

> Automatische Nachricht von Hollweg Service: Danke für Ihre Meldung, sie ist an die Rufbereitschaft gegangen.

**Notfalltaste (Servicelinie)**

> Wenn die Produktion steht oder die Sicherheit gefährdet ist, drücken Sie jetzt die 9. Sonst bleiben Sie dran.
<!-- /generated:notice -->
