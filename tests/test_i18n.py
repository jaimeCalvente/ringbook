"""The staff desk speaks German, English and Spanish: locale files, server messages, per-user language."""
import json
import re

import pytest
from conftest import PASSWORD, login

from ringbook import i18n
from ringbook.privacy import display_number
from ringbook.profiles import ROOT, all_profiles, load_profile
from ringbook.users import UserError, add_user, set_language

PLACEHOLDER = re.compile(r"\{(\w+)\}")
LOCALES = {lang: json.loads((ROOT / "locales" / f"{lang}.json").read_text(encoding="utf-8")) for lang in i18n.LANGS}


def test_the_three_locale_files_have_the_same_keys_and_no_empty_text():
    english = LOCALES["en"]
    for lang, data in LOCALES.items():
        assert set(data) == set(english), (lang, sorted(set(data) ^ set(english))[:10])
        assert all(isinstance(v, str) and v.strip() for v in data.values()), lang


def test_translations_keep_the_placeholders_of_the_english_text():
    for key, text in LOCALES["en"].items():
        for lang in ("de", "es"):
            assert set(PLACEHOLDER.findall(text)) == set(PLACEHOLDER.findall(LOCALES[lang][key])), (lang, key)


def test_nothing_is_left_in_english_in_the_german_and_spanish_files():
    # A text identical to the English one is fine for names and technical words, but not for sentences.
    allowed = set()
    for lang in ("de", "es"):
        same = [k for k, v in LOCALES[lang].items()
                if v == LOCALES["en"][k] and len(v.split()) > 3 and k not in allowed]
        assert same == [], (lang, same[:10])


def test_every_message_template_matches_only_itself():
    for key, text in LOCALES["en"].items():
        if not key.startswith("msg."):
            continue
        sample = PLACEHOLDER.sub("X", text)
        found = i18n.match(sample, terms={"X": "X"})
        assert found and found[0] == key, (key, found)


@pytest.mark.parametrize(("english", "german", "spanish"), [
    ("Address missing", "Adresse fehlt", "Falta Dirección"),
    ("Appointment rejected: the date is in the past", "Termin abgelehnt: das Datum liegt in der Vergangenheit",
     "Cita rechazado: la fecha ya ha pasado"),
    ("Booking not explicitly confirmed: the caller's answer holds back",
     "Buchung nicht ausdrücklich bestätigt: die Antwort des Anrufers bleibt zurückhaltend",
     "Reserva no confirmada de forma explícita: la respuesta de quien llama es dudosa"),
    ("Enquiry call, for staff to handle (no booking made)",
     "Anruf „Anfrage“, vom Personal zu bearbeiten (keine Buchung erstellt)",
     "Llamada «Consulta», para el personal (no se hizo reserva)"),
    ("Appointment rejected: the business is closed on that date (Karfreitag)",
     "Termin abgelehnt: der Betrieb ist an diesem Datum geschlossen (Karfreitag)",
     "Cita rechazado: el negocio está cerrado ese día (Karfreitag)"),
    ("Shorter than 8 seconds", "Kürzer als 8 Sekunden", "Menos de 8 segundos"),
    ("Address missing (and 2 more)", "Adresse fehlt (und 2 weitere)", "Falta Dirección (y 2 más)"),
    ("Appointment: not a valid phone number", "Termin: keine gültige Telefonnummer", "Cita: no es un número de teléfono válido"),
])
def test_server_messages_are_translated_with_the_businesss_field_names(english, german, spanish):
    profile = load_profile("appliance-repair-berlin")
    assert i18n.localize(english, "en", i18n.terms_for(profile, "en")) == english
    assert i18n.localize(english, "de", i18n.terms_for(profile, "de")) == german
    assert i18n.localize(english, "es", i18n.terms_for(profile, "es")) == spanish


def test_unknown_text_and_provider_errors_pass_through_unchanged():
    terms = i18n.terms_for(load_profile("appliance-repair-berlin"), "de")
    assert i18n.localize("Something nobody planned", "de", terms) == "Something nobody planned"
    assert i18n.localize("transcription failed: HTTP 500", "de", terms) == "Transkription fehlgeschlagen: HTTP 500"
    assert i18n.localize("", "de", terms) == ""
    assert i18n.localize(None, "de", terms) is None


def test_describe_gives_the_kind_and_the_parts_for_the_staff_desk():
    terms = i18n.terms_for(load_profile("appliance-repair-berlin"), "es")
    info = i18n.describe("Address rejected: the date is in the past", "es", terms)
    assert info["kind"] == "rejected"
    assert info["params"] == {"field": "Dirección", "why": "la fecha ya ha pasado"}
    assert i18n.describe("Nothing known", "es", terms)["kind"] == "other"


def test_accept_language_picks_a_supported_language():
    assert i18n.best_language("es-ES,es;q=0.9,en;q=0.8") == "es"
    assert i18n.best_language("fr-FR,fr;q=0.9,de;q=0.7") == "de"
    assert i18n.best_language("fr-FR", "en") == "en"
    assert i18n.best_language(None, "de") == "de"
    assert i18n.best_language("en;q=0.3, de;q=0.9") == "de"


def test_phone_numbers_are_written_the_way_the_business_writes_them():
    assert display_number("+4915199990311", "DE") == "01519 9990311"
    assert display_number("+34600000214", "DE") == "+34 600 00 02 14"
    assert display_number("+447700900999", "GB") == "07700 900999"
    assert display_number("+4915199990311", "GB") == "+49 1519 9990311"
    assert display_number(None, "DE") is None


# The API ------------------------------------------------------------------------------------------------------

def test_the_session_and_the_locale_endpoint(client_for):
    client = client_for()
    anonymous = client.get("/api/session", headers={"Accept-Language": "es-ES,es;q=0.9"}).json()
    assert anonymous["languages"] == ["de", "en", "es"] and anonymous["browser_language"] == "es"
    assert anonymous["default_language"] == "de"  # the business's own
    strings = client.get("/api/locale/de").json()
    assert strings["ui.nav.inbox"] == "Posteingang"
    assert all(k.startswith(("ui.", "date.", "state.", "status.", "lang.")) for k in strings)
    assert client.get("/api/locale/fr").status_code == 404
    assert login(client)["language"] == "en"
    assert client.get("/api/session").json()["language"] == "en"


def test_a_user_can_change_their_language_and_it_is_kept(client_for):
    client = client_for()
    login(client, "jonas")
    assert client.post("/api/me/language", json={"language": "es"}).json() == {"language": "es"}
    assert client.get("/api/session").json()["language"] == "es"
    assert client.get("/api/overview").status_code == 200  # the session is still valid
    assert client.post("/api/me/language", json={"language": "fr"}).status_code == 422
    client.cookies.clear()
    assert login(client, "jonas")["language"] == "es"  # stored on the user, not in the browser


def test_errors_come_back_in_the_users_language(client_for):
    client = client_for()
    assert client.post("/api/login", json={"username": "x", "password": "wrong-password"},
                       headers={"Accept-Language": "es"}).json()["detail"] == "Usuario o contraseña incorrectos."
    assert client.get("/api/overview", headers={"Accept-Language": "de"}).json()["detail"] == "Bitte zuerst anmelden."
    login(client)
    assert client.get("/api/calls/nope").json()["detail"] == "Call not found."
    client.post("/api/me/language", json={"language": "de"})
    assert client.get("/api/calls/nope").json()["detail"] == "Anruf nicht gefunden."
    client.post("/api/me/language", json={"language": "es"})
    assert client.get("/api/calls/nope").json()["detail"] == "Llamada no encontrada."
    assert client.get("/api/calls?state=nonsense").json()["detail"] == "Estado desconocido."


def test_reasons_names_and_options_are_shown_in_the_users_language(client_for):
    client = client_for()
    login(client, "anke")
    client.post("/api/me/language", json={"language": "de"})
    client.post("/api/demo/sample-calls")
    calls = client.get("/api/calls").json()["calls"]
    missing = next(c for c in calls if c["reasons"] and c["reasons"][0] == "Adresse fehlt")
    assert missing["reason_info"][0]["kind"] == "missing" and missing["reason_info"][0]["params"]["field"] == "Adresse"
    booked = next(c for c in calls if c["state"] == "booked")
    assert booked["call_type_label"] == "Neuer Auftrag"
    detail = client.get(f"/api/calls/{booked['id']}").json()
    appliance = next(f for f in detail["fields"] if f["name"] == "appliance")
    assert appliance["label"] == "Gerät" and appliance["options"][0]["label"] == "Waschmaschine"
    assert detail["caller_display"] == "01519 9990311" and detail["caller"] == "+4915199990311"
    inbox = client.get("/api/inbox").json()["items"]
    assert all(" " in i["alert"] for i in inbox) and any("fehlt" in i["alert"] for i in inbox)
    client.post("/api/me/language", json={"language": "es"})
    es = client.get(f"/api/calls/{booked['id']}").json()
    assert next(f for f in es["fields"] if f["name"] == "appliance")["options"][0]["label"] == "Lavadora"
    bookings = client.get("/api/bookings").json()
    assert bookings["field_labels"]["appointment"] == "Cita" and bookings["bookings"][0]["details"]["appliance"] == "Lavadora"


def test_a_new_account_gets_a_language_and_set_language_validates(client_for):
    client = client_for()
    db = client.app.state.workspace.active.db
    add_user(db, "lucia", "Lucía Ferrer", "staff", PASSWORD, "es")
    login(client, "lucia")
    assert client.get("/api/session").json()["language"] == "es"
    with pytest.raises(UserError, match="language must be"):
        set_language(db, "lucia", "fr")
    with pytest.raises(UserError, match="language must be"):
        add_user(db, "x.y", "X", "staff", PASSWORD, "fr")


def test_every_message_the_samples_produce_can_be_translated(client_for):
    """A server message without a template would reach German and Spanish staff in English: fail here instead."""
    client = client_for()
    login(client, "anke")
    for name in all_profiles():
        client.post("/api/demo/profile", json={"profile": name})
        client.post("/api/demo/sample-calls")
        for lang in ("de", "es"):
            client.post("/api/me/language", json={"language": lang})
            for call in client.get("/api/calls").json()["calls"]:
                assert all(r["kind"] != "other" for r in call["reason_info"]), (name, call["reasons"])
