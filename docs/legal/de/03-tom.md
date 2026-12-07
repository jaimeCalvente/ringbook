# Technische und organisatorische Maßnahmen (Art. 32 DSGVO)

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Nur Tatsachen; offene Fragen sind mit [OFFEN] markiert.**

_Erzeugt mit `python -m ringbook.tom --write` aus dem Code und den Profilen; nicht von Hand ändern._

## 1. Zugang und Zugriff (Vertraulichkeit)

- Zwei Rollen: `staff` (Posteingang, Anrufe, Buchungen) und `admin` (zusätzlich Einstellungen, Datenschutzanfragen, Prüfprotokoll). Jede Verwaltungsfunktion prüft die Rolle auf dem Server.
- Passwörter: mindestens 10 Zeichen, gespeichert als scrypt-Hash (n=16384, r=8, p=1) mit zufälligem Salt.
- Sperre: nach 5 falschen Passwörtern in Folge wird der Benutzername 15 Minuten gesperrt (auch für unbekannte Namen); zusätzlich höchstens 10 Anmeldeversuche je Adresse in 5 Minuten.
- Sitzungen: signiertes Cookie (HttpOnly, SameSite=Strict, Secure außerhalb des Demo-Modus), Laufzeit 10 Stunden, CSRF-Token bei jeder Änderung. Ein Passwortwechsel, das Sperren oder Löschen eines Kontos beendet alle Sitzungen dieses Kontos bei der nächsten Anfrage.
- Zugriffe auf Transkripte, Aufnahmen und Telefonnummern sowie Änderungen, Buchungen, Exporte und Löschungen werden im Prüfprotokoll festgehalten (Anruf-ID, Feldnamen, Zähler; nie Transkripttext oder Nummern).
- Zutritt zu Räumen und Servern, Administratorzugänge zum Server: [OFFEN]

## 2. Weitergabe und Übertragung

- Der Dienst ist nur über TLS erreichbar (Caddy mit Let's-Encrypt-Zertifikat); Antworten tragen HSTS. Weiterleitungs-Header werden nur von den konfigurierten Proxy-Adressen akzeptiert.
- Eingehende Twilio-Anfragen werden an der Twilio-Signatur gegen die öffentliche URL geprüft; Uploads von Telefonanlagen und Webhooks tragen eine HMAC-SHA256-Signatur mit Zeitstempel (Toleranz 5 Minuten, jede Signatur gilt einmal).
- Anfragegrößen sind begrenzt (64 KB für JSON, 50 MB für Uploads); Host-Header werden gegen eine Liste geprüft; Anfragen von fremden Seiten werden abgewiesen.
- Aufnahmen werden von Twilio nur von dessen API-Adresse geladen und danach bei Twilio gelöscht (Standard).

## 3. Verschlüsselung und Pseudonymisierung

- Aufnahmen, Transkripte, Einordnungen, extrahierte Angaben, Zusammenfassungen, Rufnummern sowie Name, Telefon, Adresse, Details und Notizen im Auftragsbuch sind mit Fernet (AES-128-CBC mit HMAC-SHA256) verschlüsselt. Die Schlüssel kommen aus der Umgebung des Servers, nie aus einer Datei im Datenordner; ohne sie startet der Dienst außerhalb des Demo-Modus nicht.
- Schlüsselwechsel mit `python -m ringbook.crypto rotate`; ein neuer Schlüssel steht vorn, der alte bleibt, bis die Sicherungen mit ihm abgelaufen sind.
- Rufnummern zum Wiederfinden werden als HMAC-SHA256 mit eigenem Schlüssel gespeichert (Suche, Prüfprotokoll); SQLite überschreibt gelöschte Inhalte (`secure_delete`).
- Protokolle maskieren Telefonnummern. Benachrichtigungen (E-Mail, SMS, Chat) enthalten Grund und Link, nie Transkripttext oder Rufnummer.

## 4. Datenminimierung und Löschung

- Ein Wert wird nur übernommen, wenn die zitierten Worte im Transkript stehen und zum Wert passen (Prüfung im Code, nicht im Modell); alles andere geht an das Personal.
- Spam und Kurzanrufe: Aufnahme und Transkript werden sofort gelöscht, nur Zeit, Dauer und Nummer bleiben.
- Ein stündlicher Lauf löscht Aufnahmen, dann Transkripte samt Zitaten, dann Anrufdatensätze und Buchungen im Auftragsbuch nach den Fristen des Profils (Tabelle unten). Sicherungen werden 30 Tage aufbewahrt.
- Auskunft und Löschung zu einer Rufnummer: Einstellungen, Datenschutz (siehe 08-dsar-procedure.md).

## 5. Verfügbarkeit, Belastbarkeit, Wiederherstellung

- Jeder Anruf wird in persistenten Schritten verarbeitet (Wiederholung bei Ausfall, Sperre gegen Doppelverarbeitung); nicht beantwortete Anrufe landen immer im Posteingang.
- Nächtliche verschlüsselte Sicherung (restic) in einen Speicher in der EU, Integritätsprüfung, Manifest mit Zählwerten, dokumentierter Wiederherstellungstest; der Gesundheitsendpunkt meldet das Alter der letzten Sicherung und des letzten Tests.
- Ort und Zertifizierungen des Hosters, Wiederanlaufzeit: [OFFEN]

## 6. Auftragskontrolle und Nachweise

- Weisungen des Verantwortlichen stehen im Profil (Aufnahmemodus, Fristen, Modell-Routing, Ziel der Buchungen) und in den Umgebungsvariablen; die Einstellungsseite zeigt, was gilt.
- Automatische Tests und eine Auswertung mit 144 synthetischen Anrufen in drei Sprachen laufen bei jeder Änderung; die Fake-Auswertung darf keine falsche Buchung erzeugen.
- Schulung des Personals, Verpflichtung zur Vertraulichkeit, Betriebsvereinbarung: [OFFEN]

## 7. Konfiguration der mitgelieferten Profile

### Aufbewahrungsfristen

| Profil | Aufnahmen | Transkripte | Anrufdatensätze | Auftragsbuch |
| --- | --- | --- | --- | --- |
| Kühn Hausgeräteservice | 72 Stunden | 30 Tage | 180 Tage | 365 Tage |
| Clínica Dental Marqués Soler | 24 Stunden | 7 Tage | 90 Tage | 180 Tage |
| Whitlock Hair | 48 Stunden | 14 Tage | 90 Tage | 365 Tage |
| Kanzlei Albers Voss | 24 Stunden | 14 Tage | 60 Tage | 365 Tage |
| Hollweg Verpackungsmaschinen | 72 Stunden | 30 Tage | 365 Tage | 730 Tage |

### Verarbeitung durch Sprach- und Sprachmodelle

| Profil | Verarbeitung durch Modelle | Server, die Anrufdaten erhalten dürfen |
| --- | --- | --- |
| Kühn Hausgeräteservice | nur lokal (Loopback und private Adressen) | keine |
| Clínica Dental Marqués Soler | nur lokal (Loopback und private Adressen) | keine |
| Whitlock Hair | Liste benannter Server | `api.mistral.ai` |
| Kanzlei Albers Voss | nur lokal (Loopback und private Adressen) | keine |
| Hollweg Verpackungsmaschinen | nur lokal (Loopback und private Adressen) | keine |
