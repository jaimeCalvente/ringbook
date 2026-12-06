# Verfahren: Auskunfts- und Löschanfragen (Art. 15 bis 20 DSGVO)

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert.

## Schritte

1. **Anfrage entgegennehmen und festhalten** (wer, wann, welches Recht) [OFFEN: wer ist zuständig]. Innerhalb eines Monats antworten (Art. 12 Abs. 3) [OFFEN: Verlängerung].
2. **Identität prüfen** [OFFEN: wie; zum Beispiel Rückruf unter der Nummer, nach der gefragt wird]. Ringbook ordnet Daten nur über die Rufnummer zu, die anfragende Person muss sie also nennen.
3. **Personalbereich, Datenschutz** (Rolle admin): Nummer eingeben.
4. **Auskunft / Übertragbarkeit:** *Als JSON exportieren* (auf Wunsch mit Aufnahmen). Die Datei ist die Antwort auf Art. 15 und 20 und wird im Prüfprotokoll festgehalten.
5. **Löschung:** *Löschen*, nach Bestätigung. *Auch Buchungen im Auftragsbuch löschen* nur ankreuzen, wenn kein Grund mehr besteht, sie zu behalten (Rechnungen, Gewährleistung, Steuer) [OFFEN: Aufbewahrungspflichten des Betriebs].
6. **Antworten** mit der Datei oder der Bestätigung und das Datum notieren. Das Anfrageprotokoll ohne die Daten selbst aufbewahren für [OFFEN: Dauer].

## Was eine Anfrage umfasst

Eine Anfrage zu einer Rufnummer findet jeden Anruf, bei dem die Nummer die des Anrufers oder die vom Anrufer genannte Kontaktnummer war. Sie umfasst:

- Anrufe, einschließlich Rückruf-Einträgen für verpasste Anrufe, Mailbox-Nachrichten (Aufnahme und Transkript), Hinweisen, dass ein Anrufer die Aufzeichnung abgelehnt hat, und als Spam ignorierten Anrufen (nur Zeit, Dauer und Nummer sind gespeichert);
- Aufnahmen, Transkripte, Einordnung, ausgelesene Angaben, Zusammenfassungen, Sprache, den Verlauf der Status, wer was geändert hat;
- Benachrichtigungs- und Zustellprotokolle zu diesen Anrufen (die Benachrichtigungen enthielten nie Nummer oder Transkripttext);
- Kunde, Buchungen und private Notizen im Auftragsbuch, auch einen Kunden, der unter einer anderen Nummer gespeichert ist als der, von der angerufen wurde (gefunden über die Buchungen der gefundenen Anrufe);
- unfertige Anrufe, die in der Twilio-Warteschlange stehen.

Der Export enthält all das. Die Löschung entfernt es samt den Aufnahmedateien und schreibt einen Prüfprotokoll-Eintrag, der nur einen Hash der Nummer mit Schlüssel enthält (so lässt sich die Löschung später belegen, ohne die Nummer zu behalten). Buchungen bleiben, wenn das Kästchen nicht angekreuzt ist.

## Was sie nicht umfasst

- **Sicherungen.** Gelöschte Daten können standardmäßig bis zu 30 Tage in Sicherungen bleiben. Führen Sie außerhalb von Ringbook eine Liste der in diesem Zeitraum eingegangenen Löschanfragen (Datum und Nummer) und wiederholen Sie sie nach jeder Wiederherstellung, bevor der Dienst wieder Anrufe annimmt (`docs/operations.md`).
- **Twilio.** Aufnahmen werden bei Twilio gelöscht, nachdem Ringbook sie hat (Standard); Anrufprotokolle bei Twilio folgen der Aufbewahrung von Twilio [OFFEN: Einstellungen in der Twilio-Konsole und Auftragsverarbeitungszusatz].
- **Prüfprotokoll.** Einträge über früheren Zugriff auf einen gelöschten Anruf behalten Anruf-ID und Feldnamen, keine personenbezogenen Daten; Einträge über die Löschung behalten den Hash.
- **E-Mail und Chat.** An das Personal gesendete Benachrichtigungen enthalten nur Grund und Link, nie Nummer oder Transkripttext.
- **Andere Systeme.** An ein Webhook-Ziel gesendete Buchungen liegen in jenem System [OFFEN: CRM des Betriebs].
- **Personalkonten.** Anfragen von Beschäftigten zu ihren Kontodaten: den Admin bitten, das Konto zu löschen (`python -m ringbook.users delete`); ihre Stimme in Aufnahmen wird nur über die Nummer gefunden [OFFEN].

## Widerspruch und Einschränkung

Ein Anrufer kann die Aufzeichnung zu Beginn jedes Anrufs ablehnen. Das Personal kann einen Anruf verwerfen, damit er nicht weiterverarbeitet wird. Widerruf der Einwilligung nach dem Anruf: wie eine Löschanfrage für die Aufnahme behandeln [OFFEN].
