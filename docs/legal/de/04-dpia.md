# Datenschutz-Folgenabschätzung (Art. 35 DSGVO)

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert. Gegenstand: Aufzeichnung geschäftlicher Telefonanrufe mit automatischem Auslesen von Buchungsangaben (Ringbook).

## 1. Beschreibung der Verarbeitung

**Ablauf.** Der Betrieb leitet Anrufe an eine Twilio-Nummer weiter. Twilio spielt eine automatische Ansage ab, die den Anrufer bittet, zur Aufzeichnung die 1 zu drücken. Wer die 1 drückt, wird mit den Telefonen des Personals verbunden, mit einer Zweikanal-Aufnahme (Anrufer auf einem, Personal auf dem anderen Kanal); alle anderen werden ohne Aufzeichnung verbunden, und das Personal erhält im Posteingang einen Hinweis, dass der Anrufer abgelehnt hat. Nimmt niemand ab, hört der Anrufer eine automatische Mailbox-Ansage und kann eine Nachricht hinterlassen; das Personal erhält immer einen Rückruf-Eintrag. Nach dem Anruf lädt Ringbook die Aufnahme, löscht sie bei Twilio, verschlüsselt sie, transkribiert jeden Kanal, erkennt die Sprache, ordnet den Anruf ein, entnimmt Buchungsangaben (Name, Telefon, Termin, Leistung usw.) mit den Worten, aus denen sie stammen, prüft jeden Wert im Code gegen das Transkript und legt dann entweder eine Buchung an (nur wenn jeder Pflichtwert von beiden Seiten im Gespräch bestätigt ist) oder stellt den Anruf mit dem Grund in den Posteingang. Das Personal sieht, korrigiert und bucht im Posteingang.

**Daten.** Rufnummer, Stimme, Transkript, Name, Adresse, Termin, Angaben zum Anliegen, Sprache, Zusammenfassung (in drei Sprachen), Benachrichtigungs- und Zustellprotokolle, Prüfprotokoll. Annehmende Beschäftigte: Stimme und Worte. Siehe `01-avv.md`, Abschnitt 4.

**Zwecke.** Anliegen und Termine richtig erfassen; keinen verpassten Anruf verlieren; Nachweis, was vereinbart wurde. Kein Profiling, keine Bewertung von Anrufern oder Beschäftigten, keine Werbung.

**Aufbewahrung.** Je Profil (Tabelle in `03-tom.md`): Aufnahmen in Stunden, Transkripte in Tagen, Anrufdatensätze in Tagen, Auftragsbuch in Tagen nach dem Termin. Sicherungen standardmäßig 30 Tage.

**Empfänger und Auftragsverarbeiter.** `02-subprocessors.md`. Bei `local_only`-Routing verlassen keine Anrufdaten den Server.

## 2. Notwendigkeit und Verhältnismäßigkeit

| Frage | Tatsachen |
| --- | --- |
| Rechtsgrundlage der Aufzeichnung | Einwilligung per Tastendruck nach automatischer Ansage (Art. 6 Abs. 1 lit. a); [OFFEN: ob Art. 6 Abs. 1 lit. b oder f Transkript und Buchungsdaten ohne die Aufnahme tragen und wie jedes Profil das begründen soll] |
| Transparenz | Die automatische Ansage nennt den Betrieb und sagt, dass aufgezeichnet wird und warum; weitere Informationen (Verantwortlicher, Zwecke, Aufbewahrung, Rechte) stehen im Datenschutztext, `07-website-privacy.md` [OFFEN: ob die erste Ebene mehr braucht] |
| Datenminimierung | Ein Wert wird nur übernommen, wenn seine zitierten Worte im Transkript stehen; Spam und sehr kurze Anrufe werden sofort gelöscht; Benachrichtigungen enthalten weder Transkripttext noch Rufnummer |
| Richtigkeit | Belegprüfung im Code; eine Buchung braucht die Zustimmung beider Seiten; das Personal korrigiert Werte von Hand, die Änderung wird festgehalten |
| Speicherbegrenzung | Kurze, profilspezifische Fristen, stündlich ausgeführt; Sicherungen 30 Tage [OFFEN: ob 30 Tage für bereits gelöschte Aufnahmen vertretbar sind] |
| Betroffenenrechte | Export und Löschung nach Rufnummer im Personalbereich (`08-dsar-procedure.md`); ein Anrufer kann die Aufzeichnung ablehnen und wird trotzdem bedient |
| Auftragsverarbeiter | Vertragsvorlage `01-avv.md`; Unterauftragsverarbeiter `02-subprocessors.md` |

## 3. Risiken und Maßnahmen

Eintrittswahrscheinlichkeit und Schwere: [OFFEN: vom Verantwortlichen mit dem Datenschutzbeauftragten zu bewerten].

| Risiko | Maßnahmen in der Software | Offene Frage |
| --- | --- | --- |
| Unbefugter Zugriff auf Aufnahmen, Transkripte, Nummern | Verschlüsselung gespeicherter Daten, Rollen, Sperre, Prüfprotokoll, TLS (`03-tom.md`) | [OFFEN] Zugriffsrechte der Administratoren des Hosters |
| Aufzeichnung ohne Zustimmung | Aufzeichnung beginnt erst nach dem Tastendruck; Ablehnung wird beachtet und vermerkt; das Personal kann keine Aufzeichnung starten | [OFFEN] ein Anrufer, der schweigt, gilt als nicht zustimmend |
| Falsche Buchung durch einen falsch verstandenen oder erfundenen Wert | Prüfung im Code, Bestätigung beider Seiten, Zweifelhaftes geht ans Personal; Auswertungssätze ohne falsche Buchung | [OFFEN] akzeptable Fehlerquote für einen Pilot |
| Gespräche der Beschäftigten aufgezeichnet | Informationsblatt `06-staff-information.md`; keine Bewertung des Personals | [OFFEN] Betriebsvereinbarung, Einwilligung oder andere Grundlage für Beschäftigte |
| Zu lange Aufbewahrung | Stündliche Löschung je Profil; sicheres Löschen | [OFFEN] Sicherungen |
| Übermittlung an einen Modellanbieter | Standard `local_only`; benannte Server nur bei `allowlist` | [OFFEN] Land und Grundlage je Server |
| Irreführende SMS oder Mailbox-Ansagen | Jeder automatische Text sagt, dass er automatisch ist; SMS an Anrufer standardmäßig aus | [OFFEN] Wortlaut und Grundlage für SMS |
| Verlust von Daten oder Dienst | Persistente Schritte, nächtliche Sicherung, Wiederherstellungstest | [OFFEN] Wiederanlaufzeit |

## 4. Ergebnis

Restrisiko und Entscheidung über die vorherige Konsultation (Art. 36): [OFFEN]. Geprüft von [OFFEN], Datum [OFFEN].

## 5. Besondere Kategorien: Gesundheitsdaten (Profil Zahnarztpraxis)

**Tatsachen.** Das Valencia-Profil ist für eine Zahnarztpraxis. Anrufe können Gesundheitsangaben enthalten (Schmerzen, Behandlung, der Zustand eines Angehörigen). Das Profil zeichnet nur nach Einwilligung per Tastendruck auf; bewahrt Aufnahmen 24 Stunden, Transkripte 7 Tage und Anrufdatensätze 90 Tage auf (siehe `03-tom.md`); leitet Modelle nur `local_only`; und stellt jede Behandlungsfrage (`treatment_question`) in den Posteingang, statt sie zu beantworten. Eine Buchung speichert einen Anlass aus einer festen Liste (Kontrolle, Reinigung, Schmerzen, Kieferorthopädie) und freie Hinweise des Anrufers.

**Offene Fragen an die Rechtsanwältin oder den Rechtsanwalt.**
- Art. 9 DSGVO: Ist die Einwilligung per Tastendruck eine „ausdrückliche Einwilligung“ (Art. 9 Abs. 2 lit. a), oder gilt für Buchung und Behandlung Art. 9 Abs. 2 lit. h mit Abs. 3? [OFFEN]
- Deutschland, falls eine deutsche Praxis das Zahnarztprofil nutzt: §203 StGB (Verletzung von Privatgeheimnissen) betrifft Ärzte, Zahnärzte und Rechtsanwälte; Dienstleister, die an der Tätigkeit mitwirken, müssen zur Verschwiegenheit verpflichtet werden (§203 Abs. 3 und 4). Was muss die Verpflichtung des Auftragsverarbeiters enthalten? [OFFEN] Dasselbe gilt für das Profil der Hamburger Kanzlei (Rechtsanwälte, §203 StGB, Berufsgeheimnis).
- Spanien: LOPDGDD (Ley Orgánica 3/2018) und die Regeln zur Patientenakte (Ley 41/2002); ist hier eine Folgenabschätzung Pflicht, und welche Unterlagen muss die Praxis führen? [OFFEN]
- Sind Anrufaufnahmen von Patienten Teil der Krankenakte? [OFFEN]
- Soll das Zahnarztprofil überhaupt aufzeichnen oder nur die Buchung behalten? [OFFEN]
