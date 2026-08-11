"""Testes de redação de secrets em logs (§33, §34)."""
from core.logging_filters import redact, redact_mapping


def test_redact_hides_long_token_like_strings():
    value = "token=abcdefghijklmnopqrstuvwxyz0123456789"
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in redact(value)


def test_redact_mapping_hides_known_secret_keys():
    data = {
        "access_token": "supersecrettoken12345",
        "refresh_token": "anothersecrettoken6789",
        "client_secret": "clientsecretvalue",
        "password": "mypassword",
        "user_id": "123",
    }
    cleaned = redact_mapping(data)
    assert cleaned["access_token"] == "[REDACTED]"
    assert cleaned["refresh_token"] == "[REDACTED]"
    assert cleaned["client_secret"] == "[REDACTED]"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["user_id"] == "123"  # dado não sensível permanece


def test_redact_mapping_is_recursive():
    data = {"nested": {"api_key": "abc123def456ghi789"}}
    cleaned = redact_mapping(data)
    assert cleaned["nested"]["api_key"] == "[REDACTED]"
