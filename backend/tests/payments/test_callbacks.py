"""Unit tests for the callback transport (P3.6)."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.payments.callbacks import HttpWebhookTransport, build_body
from app.payments.mock import MOCK_WEBHOOK_SECRET
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload


class _Recorder(BaseHTTPRequestHandler):
    captured: dict[str, Any] = {}
    status_code = 200

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length", "0"))
        _Recorder.captured = {
            "path": self.path,
            "body": self.rfile.read(length),
            "signature": self.headers.get(WEBHOOK_SIGNATURE_HEADER),
        }
        self.send_response(_Recorder.status_code)
        self.end_headers()

    def log_message(self, *args: Any) -> None:  # silence the test server
        return


@pytest.fixture()
def local_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}/api/v1/webhooks/payments"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_build_body_matches_the_webhook_payload() -> None:
    body = build_body("evt_1", "mockpay_x")

    assert json.loads(body) == {
        "event_id": "evt_1",
        "payment_reference": "mockpay_x",
    }


def test_the_transport_signs_and_posts(local_server: str) -> None:
    _Recorder.status_code = 200
    body = build_body("evt_1", "mockpay_x")
    signature = sign_payload(MOCK_WEBHOOK_SECRET, body)

    delivered = HttpWebhookTransport(timeout_seconds=2).post(
        local_server, body, signature
    )

    assert delivered is True
    assert _Recorder.captured["body"] == body
    assert _Recorder.captured["signature"] == signature
    assert _Recorder.captured["path"] == "/api/v1/webhooks/payments"


def test_a_non_2xx_response_is_a_failed_delivery(local_server: str) -> None:
    _Recorder.status_code = 500
    body = build_body("evt_1", "mockpay_x")

    delivered = HttpWebhookTransport(timeout_seconds=2).post(
        local_server, body, sign_payload(MOCK_WEBHOOK_SECRET, body)
    )

    assert delivered is False


def test_a_closed_port_is_a_failed_delivery() -> None:
    body = build_body("evt_1", "mockpay_x")

    delivered = HttpWebhookTransport(timeout_seconds=1).post(
        "http://127.0.0.1:9/api/v1/webhooks/payments",
        body,
        sign_payload(MOCK_WEBHOOK_SECRET, body),
    )

    assert delivered is False
