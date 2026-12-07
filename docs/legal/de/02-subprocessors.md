# Unterauftragsverarbeiter

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt.** Nur Tatsachen. Offene Fragen sind mit [OFFEN] markiert.

| Unterauftragsverarbeiter | Zweck | Daten | Ort und Hinweise |
| --- | --- | --- | --- |
| Twilio (Twilio Ireland Limited) | Rufnummer, Weiterleitung, Aufzeichnung, Mailbox, SMS falls eingeschaltet | Rufnummer, Anrufaudio während des Anrufs, die Aufnahme bis Ringbook sie geladen und gelöscht hat (Standard), SMS-Inhalt | Konto in der Region Irland (`RINGBOOK_TWILIO_API_BASE`). [OFFEN: Auftragsverarbeitungszusatz von Twilio und Übermittlungsmechanismus] |
| Hosting-Anbieter | Server, auf dem Ringbook läuft und der die verschlüsselte Datenbank und das Audio hält | Alle Daten in verschlüsselter Form; die Schlüssel liegen in der Umgebung des Servers | [OFFEN: Anbieter, Land des Rechenzentrums, Vertrag] |
| Sicherungsspeicher | Verschlüsselte nächtliche Sicherung von Datenbank und Audio (restic), 30 Tage | Nur verschlüsselte Daten; die Anwendungsschlüssel liegen dort nicht | [OFFEN: Anbieter (zum Beispiel eine Hetzner Storage Box), Land, Vertrag] |
| E-Mail-Anbieter (SMTP) | Benachrichtigungen an das Personal | Hinweistext mit Link, nie Transkripttext oder Rufnummer | [OFFEN: Anbieter oder eigener Mailserver des Betriebs] |
| Anbieter für Sprach- und Sprachmodelle | Transkription und Einordnung, nur wenn das Profil auf einen benannten Server leitet | Anrufaudio (Sprache) und Transkripttext (Sprachmodell) | Nur bei `allowlist`-Routing; siehe Tabelle unten. Bei `local_only` verlassen keine Anrufdaten den Server |
| Adressdienst (OpenCage GmbH, Berlin), optional | Prüft, ob eine auf der Aufnahme gehörte Adresse existiert (`RINGBOOK_GEOCODER_PROVIDER=opencage`) | Nur der Adresstext, nie Name oder Nummer des Anrufers; gesendet mit `no_record=1` | Server laut OpenCage in der EU (Deutschland, Finnland); Anfragen laut OpenCage nach sechs Monaten gelöscht. [OFFEN: Auftragsverarbeitungsvertrag, Löschfrist und `no_record` bestätigen] |

## Modell-Routing je Profil

<!-- generated:routing -->
| Profil | Verarbeitung durch Modelle | Server, die Anrufdaten erhalten dürfen |
| --- | --- | --- |
| Kühn Hausgeräteservice | nur lokal (Loopback und private Adressen) | keine |
| Clínica Dental Marqués Soler | nur lokal (Loopback und private Adressen) | keine |
| Whitlock Hair | Liste benannter Server | `api.mistral.ai` |
| Kanzlei Albers Voss | nur lokal (Loopback und private Adressen) | keine |
| Hollweg Verpackungsmaschinen | nur lokal (Loopback und private Adressen) | keine |
<!-- /generated:routing -->

Ein Server in der Tabelle erhält Anrufdaten nur, wenn auch die Umgebung ihn erlaubt (`RINGBOOK_PRIVACY_MODE`, `RINGBOOK_ALLOWED_MODEL_HOSTS`); es gilt jeweils die strengere Einstellung. Die Einstellungsseite listet jeden Server, der Anrufdaten erhält. Für jeden oben genannten Server: [OFFEN: Firma, Land, Vertrag, Übermittlungsgrundlage, ob der Anbieter Daten zum Training nutzt].

## Änderungen

[OFFEN: wie und wann der Verantwortliche über einen neuen Unterauftragsverarbeiter informiert wird]
