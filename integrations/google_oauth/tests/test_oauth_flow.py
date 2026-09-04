"""Testes do fluxo OAuth real do Google (§9 Fase 2)."""
import pytest
import responses
from django.test import Client

pytestmark = pytest.mark.django_db


def test_start_redirects_with_state(settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = "client-id"
    settings.GOOGLE_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/google/callback"
    client = Client()
    response = client.get("/api/oauth/google/start", {"whatsapp_number": "5571999990000"})
    assert response.status_code == 200
    assert "accounts.google.com" in response.content.decode()


@responses.activate
def test_callback_exchanges_code_and_persists_encrypted_token(settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = "client-id"
    settings.GOOGLE_OAUTH_CLIENT_SECRET = "client-secret"
    settings.GOOGLE_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/google/callback"

    client = Client()
    start_response = client.get("/api/oauth/google/start", {"whatsapp_number": "5571999990000"})
    import re

    state = re.search(r"state=([^&\"]+)", start_response.content.decode()).group(1)

    responses.add(
        responses.POST,
        "https://oauth2.googleapis.com/token",
        json={
            "access_token": "real-access-token-value",
            "refresh_token": "real-refresh-token-value",
            "expires_in": 3599,
            "scope": "https://www.googleapis.com/auth/calendar https://www.googleapis.com/auth/gmail.readonly",
        },
        status=200,
    )

    callback_response = client.get("/api/oauth/google/callback", {"code": "auth-code-123", "state": state})
    assert callback_response.status_code == 200
    assert callback_response.json()["status"] == "connected"

    from core.models import Integration, User

    user = User.objects.get(whatsapp_number="5571999990000")
    calendar_integration = Integration.objects.get(user=user, provider="google", name="calendar")
    assert calendar_integration.status == Integration.Status.CONNECTED

    token = calendar_integration.oauth_token
    # Nunca em texto puro no banco:
    assert "real-access-token-value" not in token.access_token_encrypted
    assert "real-refresh-token-value" not in token.refresh_token_encrypted
    # Mas decifra corretamente em memória:
    assert token.access_token == "real-access-token-value"
    assert token.refresh_token == "real-refresh-token-value"

    # gmail também deve ter sido conectado com o mesmo token
    gmail_integration = Integration.objects.get(user=user, provider="google", name="gmail")
    assert gmail_integration.status == Integration.Status.CONNECTED
