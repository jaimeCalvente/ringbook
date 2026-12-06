# Hinweis zur KI-Verordnung (Verordnung (EU) 2024/1689)

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert.

## Was Ringbook ist und was nicht

- Ringbook führt **kein** Gespräch mit Anrufern und gibt sich nicht als Person aus. Eine Person nimmt den Anruf an. Was Anrufer von Ringbook hören, sind feste Texte, die der Betrieb in seinem Profil schreibt (Einwilligungsansage, Hinweis, dass nicht aufgezeichnet wird, Mailbox-Ansage), von der Sprachausgabe von Twilio vorgelesen, und optional eine SMS (Buchungslink, Dank nach einer Mailbox-Nachricht), die standardmäßig aus ist.
- Jeder dieser Texte sagt, dass er eine automatische Nachricht ist, auf Deutsch, Englisch und Spanisch. Ein Test schlägt fehl, wenn ein mitgeliefertes Profil einen Text für Anrufer ohne diese Angabe hat.
- KI wird nach dem Anruf auf der Aufnahme eingesetzt: Spracherkennung und ein Sprachmodell, das den Anruf einordnet und Buchungsangaben vorschlägt. Die Ausgabe des Modells wird nicht als Tatsache gezeigt: Code prüft jeden Wert gegen das Gesagte, und eine Buchung entsteht nur, wenn alle Prüfungen bestehen; sonst entscheidet das Personal. Es gibt keine Emotionserkennung, keine biometrische Identifizierung (die Stimme dient nicht dazu, jemanden zu identifizieren) und keine Bewertung von Anrufern oder Beschäftigten.

## Fragen

- Art. 50 Abs. 1 (Information, dass man mit einem KI-System interagiert): nicht einschlägig, da Ringbook nicht im Gespräch interagiert; [OFFEN: bestätigen, und ob die synthetische Stimme, die feste Texte vorliest, daran etwas ändert] (Art. 50 Abs. 2 und 4).
- Einordnung des Systems und der Rolle des Betriebs als Betreiber; keine Anwendung nach Anhang III ist beabsichtigt [OFFEN: je Profil bestätigen, insbesondere für Anrufe von Beschäftigten].
- Art. 4 (KI-Kompetenz) für das Personal des Betriebs [OFFEN: Schulung].
- Eigene Pflichten der Anbieter von Sprach- und Sprachmodellen, wenn ein Cloud-Server erlaubt ist (`allowlist`-Routing, `02-subprocessors.md`) [OFFEN].

## Die Texte

Die genauen Texte jedes Profils in jeder Sprache stehen in `05-recording-notice.md`.
