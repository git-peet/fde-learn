"""Unit tests for the webhook signature helpers (P3.3)."""

from app.payments.signatures import sign_payload, verify_signature

SECRET = "test-secret"
BODY = b'{"event_id": "evt_1", "payment_reference": "mockpay_x"}'


def test_a_correct_signature_verifies() -> None:
    assert verify_signature(SECRET, BODY, sign_payload(SECRET, BODY)) is True


def test_a_tampered_body_fails() -> None:
    signature = sign_payload(SECRET, BODY)

    assert verify_signature(SECRET, BODY + b" ", signature) is False


def test_a_wrong_secret_fails() -> None:
    signature = sign_payload("other-secret", BODY)

    assert verify_signature(SECRET, BODY, signature) is False


def test_a_missing_header_fails() -> None:
    assert verify_signature(SECRET, BODY, None) is False
    assert verify_signature(SECRET, BODY, "") is False


def test_a_malformed_header_fails() -> None:
    assert verify_signature(SECRET, BODY, "not-a-signature") is False
    assert verify_signature(SECRET, BODY, "md5=deadbeef") is False


def test_an_empty_secret_never_verifies() -> None:
    assert verify_signature("", BODY, sign_payload("", BODY)) is False


def test_signatures_are_prefixed_with_the_algorithm() -> None:
    assert sign_payload(SECRET, BODY).startswith("sha256=")
