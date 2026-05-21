import hashlib
import hmac

from app.security.webhook import verify_webhook_signature


def test_verify_webhook_signature_valid():
    secret = "test_secret"
    payload = b'{"entry":[]}'
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    header = f"sha256={digest}"
    assert verify_webhook_signature(payload, header, secret) is True


def test_verify_webhook_signature_invalid():
    assert verify_webhook_signature(b"{}", "sha256=deadbeef", "secret") is False


def test_verify_webhook_signature_missing_header():
    assert verify_webhook_signature(b"{}", None, "secret") is False
