import json
import socketserver
import threading
from email import message_from_string, policy

import httpx
from conftest import count, run_fixture

from ringbook.notify import Notifier
from ringbook.pipeline import Pipeline


class Mailbox(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 test ESMTP\r\n")
        while line := self.rfile.readline():
            command = line.split(maxsplit=1)[0].upper()
            if command == b"DATA":
                self.wfile.write(b"354 go ahead\r\n")
                chunks = []
                while (chunk := self.rfile.readline()) != b".\r\n":
                    chunks.append(chunk)
                self.server.messages.append(b"".join(chunks).decode())
                self.wfile.write(b"250 queued\r\n")
            elif command == b"QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                self.wfile.write(b"250 OK\r\n")


def test_alerts_go_to_email_and_chat_once_without_personal_data(services_for, fixtures):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mailbox)
    server.messages = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    posted = []
    transport = httpx.MockTransport(lambda request: posted.append(json.loads(request.content)) or httpx.Response(200))
    try:
        services = services_for("hair-salon-manchester", settings={
            "smtp_host": "127.0.0.1", "smtp_port": server.server_address[1],
            "chat_webhook_url": "https://chat.example.test/hooks/abc"})
        services.notifier = Notifier(services.settings, services.profile, transport=transport)
        call = run_fixture(services, fixtures["manchester-02-not-confirmed"])
        Pipeline(services).run(call.id)
        services.notifier.alert(call.id, "Booking not explicitly confirmed on the call")
    finally:
        server.shutdown()
        server.server_close()

    assert call.state == "needs_staff"
    assert len(server.messages) == 1 and len(posted) == 1
    assert count(services, "deliveries", "status='sent'") == 2
    email = message_from_string(server.messages[0], policy=policy.default)
    for text in (email.get_content(), posted[0]["text"]):
        assert f"http://127.0.0.1/calls/{call.id}" in text
        assert "not explicitly confirmed" in text
        for private in ("Ryan", "Patel", "wife", "07700", "900582", "Saturday"):
            assert private not in text


def test_a_failed_channel_is_recorded_and_tried_again_next_time(services_for, fixtures):
    attempts = []

    def flaky(request):
        attempts.append(request)
        return httpx.Response(500 if len(attempts) == 1 else 200)

    services = services_for("hair-salon-manchester", settings={"chat_webhook_url": "https://chat.example.test/h"})
    services.notifier = Notifier(services.settings, services.profile, transport=httpx.MockTransport(flaky))
    call = run_fixture(services, fixtures["manchester-02-not-confirmed"])
    assert count(services, "deliveries", "status='failed'") == 1
    services.notifier.alert(call.id, "Booking not explicitly confirmed on the call")
    services.notifier.alert(call.id, "Booking not explicitly confirmed on the call")
    assert len(attempts) == 2
    assert count(services, "deliveries", "status='sent'") == 1
