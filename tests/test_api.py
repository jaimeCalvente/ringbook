from conftest import PASSWORD, login


def load_samples(client):
    response = client.post("/api/demo/sample-calls")
    assert response.status_code == 200, response.text
    return response.json()["created"]


def test_the_api_needs_a_session_and_roles_are_enforced(client_for):
    client = client_for()
    assert client.get("/api/overview").status_code == 401
    assert client.post("/api/login", json={"username": "anke", "password": "wrong-password"}).status_code == 401
    login(client, "jonas")
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/settings").status_code == 403
    assert client.post("/api/privacy/export", json={"phone": "+4915199990311"}).status_code == 403
    assert client.get("/api/audit").status_code == 403


def test_writes_need_the_csrf_token_and_a_same_origin_request(client_for):
    client = client_for()
    login(client)
    token = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/demo/sample-calls").status_code == 403
    assert client.post("/api/demo/sample-calls", headers={"X-CSRF-Token": "forged"}).status_code == 403
    cross = client.post("/api/demo/sample-calls", headers={"X-CSRF-Token": token, "Origin": "https://evil.test"})
    assert cross.status_code == 403
    assert client.post("/api/demo/sample-calls", headers={"X-CSRF-Token": token}).status_code == 200


def test_responses_carry_security_headers(client_for):
    client = client_for()
    response = client.get("/api/session")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/", headers={"host": "evil.test"}).status_code == 400
    for page in ("/calls/abc123", "/inbox/abc123", "/inbox", "/overview", "/privacy", "/settings"):
        assert client.get(page).status_code == 200
    assert client.get("/static/fonts/geist-variable.woff2").status_code == 200
    assert client.get("/static/fonts/../app.py").status_code == 404
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/..%2Fapp.py").status_code == 404


def test_a_signed_out_session_cookie_stops_working(client_for):
    client = client_for()
    login(client)
    cookie = client.cookies.get("ringbook_session")
    assert client.post("/api/logout").status_code == 200
    client.cookies.set("ringbook_session", cookie)
    assert client.get("/api/overview").status_code == 401


def test_inbox_calls_and_bookings_for_the_front_end(client_for):
    client = client_for()
    login(client)
    created = load_samples(client)
    assert len(created) == 6
    overview = client.get("/api/overview").json()
    assert overview["all_time"] == {"booked": 1, "needs_staff": 4, "ignored": 1}
    # Sample calls keep their weekday, so how many fall inside the last seven days depends on today.
    week = sum(overview["last_7_days"].values())
    assert 1 <= week <= 6
    assert week == sum(n for day in overview["days"] for key, n in day.items() if key != "date")
    assert overview["models"]["hosts_in_use"] == []
    inbox = client.get("/api/inbox").json()["items"]
    assert len(inbox) == 4
    assert {item["alert"] for item in inbox} >= {"Address missing",
                                                  "Address rejected: the quoted words are not in the transcript"}
    bookings = client.get("/api/bookings").json()["bookings"]
    assert len(bookings) == 1 and bookings[0]["customer_name"] == "Katrin Hoffmann"
    assert len(client.get("/api/calls", params={"state": "needs_staff"}).json()["calls"]) == 4


def test_call_detail_hides_the_transcript_until_it_is_opened_and_audits_the_view(client_for):
    client = client_for()
    login(client, "jonas")
    client.headers.pop("X-CSRF-Token")
    login(client)
    load_samples(client)
    item = next(i for i in client.get("/api/inbox").json()["items"] if i["alert"] == "Address missing")
    detail = client.get(f"/api/calls/{item['id']}").json()
    assert "segments" not in detail
    assert {f["name"]: f["status"] for f in detail["fields"]}["address"] == "missing"
    assert detail["can_book"] is True
    transcript = client.get(f"/api/calls/{item['id']}/transcript").json()
    assert transcript["segments"][0]["text"] == "Kühn Hausgeräteservice, Brandt am Apparat."
    assert transcript["quotes"]["appointment"] == "Donnerstag um 14 Uhr, ja, das machen wir so."
    audit = client.get("/api/audit", params={"call_id": item["id"]}).json()["entries"]
    assert [e["action"] for e in audit] == ["transcript.viewed"]
    assert audit[0]["actor"] == "anke"


def test_staff_fix_a_field_and_book_through_the_api(client_for):
    client = client_for()
    login(client)
    load_samples(client)
    item = next(i for i in client.get("/api/inbox").json()["items"] if i["alert"] == "Address missing")
    url = f"/api/calls/{item['id']}"
    assert client.patch(f"{url}/fields", json={"fields": {"phone": "12"}}).status_code == 409
    changed = client.patch(f"{url}/fields", json={"fields": {"address": "Sonnenallee 120, 12045 Berlin"}})
    assert changed.status_code == 200
    assert client.post(f"{url}/book").json() == {"state": "booked"}
    assert client.post(f"{url}/book").status_code == 409
    assert len(client.get("/api/bookings").json()["bookings"]) == 2
    assert all(i["id"] != item["id"] for i in client.get("/api/inbox").json()["items"])


def test_resolving_an_alert_removes_it_from_the_inbox(client_for):
    client = client_for()
    login(client, "jonas")
    client.headers.pop("X-CSRF-Token")
    login(client)
    load_samples(client)
    item = next(i for i in client.get("/api/inbox").json()["items"] if i["call_type"] == "reschedule")
    assert client.post(f"/api/calls/{item['id']}/resolve", json={"resolution": "handled"}).status_code == 200
    assert all(i["id"] != item["id"] for i in client.get("/api/inbox").json()["items"])


def test_admin_privacy_actions_and_settings(client_for):
    client = client_for()
    login(client)
    load_samples(client)
    settings = client.get("/api/settings").json()
    assert settings["profile"]["recording"]["mode"] == "consent_first"
    assert settings["models"]["privacy"]["mode"] == "local_only"
    assert settings["staff_numbers"] == ["+49********01", "+49*********02"]
    export = client.post("/api/privacy/export", json={"phone": "0151 99990311"})
    assert export.status_code == 200 and len(export.json()["calls"]) == 1
    assert client.post("/api/privacy/delete", json={"phone": "0151 99990311", "confirm": False}).status_code == 422
    deleted = client.post("/api/privacy/delete", json={"phone": "0151 99990311", "confirm": True})
    assert deleted.json()["deleted"]["calls"] == 1
    assert client.post("/api/privacy/export", json={"phone": "not a number"}).status_code == 422
    assert client.post("/api/retention/run").status_code == 200


def test_the_session_endpoint_offers_the_demo_password_only_in_seed_mode(client_for):
    client = client_for()
    assert client.get("/api/session").json()["demo_password"] is None
    assert PASSWORD not in client.get("/api/session").text


def test_numbers_are_masked_in_the_call_log_until_revealed_and_the_reveal_is_audited(client_for):
    client = client_for()
    login(client)
    load_samples(client)
    masked = client.get("/api/calls").json()["calls"]
    assert all("*" in c["caller"] for c in masked if c["caller"])
    revealed = client.get("/api/calls", params={"reveal": True}).json()["calls"]
    assert "+4915199990311" in {c["caller"] for c in revealed}
    actions = [e["action"] for e in client.get("/api/audit").json()["entries"]]
    assert "numbers.revealed" in actions


def test_the_transcript_marks_where_each_accepted_value_was_said(client_for):
    client = client_for()
    login(client)
    load_samples(client)
    booked = next(c for c in client.get("/api/calls").json()["calls"] if c["state"] == "booked")
    transcript = client.get(f"/api/calls/{booked['id']}/transcript").json()
    marks = {(h["field"], transcript["segments"][h["segment"]]["text"][h["start"]:h["end"]])
             for h in transcript["highlights"]}
    assert ("address", "Kastanienallee 41, 10435 Berlin") in marks
    assert ("callout_fee", "Die Anfahrt kostet 59 Euro") in marks
    assert ("confirmation", "Das passt mir gut, vielen Dank") in marks
    detail = client.get(f"/api/calls/{booked['id']}").json()
    assert [e["state"] for e in detail["timeline"]] == ["received", "stored", "transcribed", "classified",
                                                        "extracted", "checked", "booked"]
    booking = client.get("/api/bookings").json()["bookings"][0]
    assert booking["call_id"] == booked["id"]
    assert booking["details"]["appliance"] == "Washing machine"  # shown in the user's language (English here)
    assert booking["notes"][0]["body"].endswith(f"/calls/{booked['id']}")


def test_demo_mode_switches_profile_and_keeps_each_businesses_calls_apart(client_for):
    client = client_for()
    login(client)
    load_samples(client)
    profiles = client.get("/api/demo").json()["profiles"]
    assert len(profiles) == 5
    assert client.post("/api/demo/profile", json={"profile": "dental-clinic-valencia"}).status_code == 200
    assert client.get("/api/calls").json()["calls"] == []
    assert len(load_samples(client)) == 4
    calls = client.get("/api/calls").json()["calls"]
    assert {c["call_type"] for c in calls} >= {"new_appointment", "cancellation"}
    assert client.get("/api/session").json()["business_name"] == "Clínica Dental Marqués Soler"
    assert client.post("/api/demo/profile", json={"profile": "nowhere"}).status_code == 422
    client.post("/api/demo/profile", json={"profile": "appliance-repair-berlin"})
    assert len(client.get("/api/calls").json()["calls"]) == 6


def test_demo_endpoints_are_off_outside_demo_mode(client_for):
    client = client_for(settings={"public_url": "https://127.0.0.1"})  # outside demo mode cookies are Secure
    login(client)
    assert client.post("/api/demo/sample-calls").status_code == 404
    assert client.post("/api/demo/profile", json={"profile": "law-firm-hamburg"}).status_code == 404
