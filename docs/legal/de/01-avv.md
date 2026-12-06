# Auftragsverarbeitungsvertrag (Art. 28 DSGVO), Vorlage

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert.

## 1. Parteien

- Verantwortlicher: [Betrieb, Rechtsform, Anschrift, Vertretung] [OFFEN]
- Auftragsverarbeiter: [Betreiber des Ringbook-Dienstes, Rechtsform, Anschrift] [OFFEN: welche Firma den Dienst für den Betrieb betreibt]
- Datenschutzkontakte beider Parteien [OFFEN]

## 2. Gegenstand und Dauer

Der Auftragsverarbeiter betreibt Ringbook für den Verantwortlichen: Er erhält Aufnahmen der geschäftlichen Telefonanrufe des Verantwortlichen, wandelt sie in Text um, ordnet sie nach Art ein, entnimmt ihnen Buchungsangaben, prüft diese Angaben gegen das Gesagte und legt Buchungen an oder stellt den Anruf in den Posteingang des Personals. Der Vertrag gilt, solange der Dienst erbracht wird [OFFEN: Laufzeit und Kündigung].

## 3. Art und Zweck der Verarbeitung

- Entgegennahme von Anrufen, die an eine Twilio-Nummer weitergeleitet werden; Aufzeichnung erst nach Zustimmung des Anrufers (Tastendruck); Mailbox, wenn niemand abnimmt.
- Verschlüsselte Speicherung, Transkription, Einordnung, Auslesen von Buchungsangaben, Belegprüfung, Buchung im eingebauten Auftragsbuch oder an ein Webhook-Ziel, Benachrichtigung des Personals (Posteingang, E-Mail, optional SMS und Chat), optionale SMS an Anrufer (standardmäßig aus).
- Löschung nach Aufbewahrungsfristen sowie Auskunft und Löschung zu einer Rufnummer.

## 4. Arten personenbezogener Daten und Betroffene

- Anrufer: Rufnummer, Stimme, Transkript, Name, Adresse, Termin, Angaben zum Anliegen, Sprache des Anrufs. Beim Zahnarztprofil zusätzlich Gesundheitsdaten (Art. 9 DSGVO), siehe Datenschutz-Folgenabschätzung.
- Beschäftigte des Verantwortlichen, die den Anruf annehmen: ihre Stimme und das, was sie sagen, ggf. Name.
- Nutzer von Ringbook beim Personal: Name, Benutzername, Passwort-Hash, Rolle, Sprache, Einträge im Prüfprotokoll.

## 5. Weisungen

Der Verantwortliche weist den Auftragsverarbeiter über das Betriebsprofil (Aufnahmemodus, Aufbewahrungsfristen, Modell-Routing, Ziel der Buchungen) und die Einstellungen des Servers an. Die Einstellungsseite zeigt, was gilt. Weitere Weisungen in Textform [OFFEN: Ansprechpartner und Form].

## 6. Vertraulichkeit

Personen, die die Daten verarbeiten, sind zur Vertraulichkeit verpflichtet [OFFEN: Verpflichtungserklärung]. Zum Berufsgeheimnis (§203 StGB, Rechtsanwälte und Ärzte) siehe die Datenschutz-Folgenabschätzung, Abschnitt besondere Kategorien.

## 7. Sicherheit

Die technischen und organisatorischen Maßnahmen stehen in `03-tom.md` (aus der Software und den Profilen erzeugt) und sind Teil dieses Vertrags. Maßnahmen, die die Software nicht kennen kann, sind dort mit [OFFEN] markiert.

## 8. Unterauftragsverarbeiter

Die Unterauftragsverarbeiter stehen in `02-subprocessors.md`. [OFFEN: allgemeine Genehmigung mit Information über Änderungen oder besondere Genehmigung; Frist]. Der Auftragsverarbeiter legt jedem Unterauftragsverarbeiter dieselben Pflichten auf.

## 9. Unterstützung bei Betroffenenrechten

Ringbook exportiert alles, was zu einer Rufnummer gespeichert ist, als JSON und löscht es auf Anweisung (Einstellungen, Datenschutz), siehe `08-dsar-procedure.md`. Anfragen, die der Auftragsverarbeiter erhält, leitet er unverzüglich an den Verantwortlichen weiter [OFFEN: Frist].

## 10. Unterstützung bei Art. 32 bis 36

Der Auftragsverarbeiter unterstützt bei Sicherheit, Meldung von Verletzungen, Folgenabschätzung und Konsultation der Aufsichtsbehörde. Meldung einer Verletzung an den Verantwortlichen: [OFFEN: Frist in Stunden].

## 11. Löschung und Rückgabe

Daten werden nach den Fristen im Profil gelöscht (Tabelle in `03-tom.md`). Sicherungen werden für die Dauer der Sicherungsaufbewahrung gehalten und enthalten bis dahin gelöschte Daten. Am Ende des Vertrags kann der Verantwortliche seine Daten exportieren; der Auftragsverarbeiter löscht den Rest [OFFEN: Frist; Umgang mit Sicherungen].

## 12. Nachweise und Kontrollen

Das Prüfprotokoll und die Einstellungsseite zeigen, wer was angesehen hat und was gilt. Der Verantwortliche darf den Auftragsverarbeiter prüfen [OFFEN: Ankündigung, Häufigkeit, Kosten].

## 13. Übermittlung in Drittländer

Die Verarbeitung findet in der EU statt (Hosting [OFFEN: Anbieter und Land]; Twilio-Konto in der Region Irland). Ein Server für Sprach- oder Sprachmodelle wird nur genutzt, wenn die `allowlist` des Profils ihn nennt (siehe `02-subprocessors.md`) [OFFEN: Land jedes solchen Servers und Übermittlungsgrundlage, falls außerhalb der EU/des EWR].

## 14. Haftung und Kosten

[OFFEN]
