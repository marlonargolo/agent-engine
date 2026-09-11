"""Testes do fluxo OAuth real do Login do Facebook."""
import re

import pytest
import responses
from django.test import Client

pytestmark = pytest.mark.django_db


def test_start_returns_link_with_dialog_url(settings):
    settings.FACEBOOK_OAUTH_CLIENT_ID = "client-id"
    settings.FACEBOOK_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/facebook/callback"
    client = Client()
    response = client.get("/api/oauth/facebook/start", {"whatsapp_number": "5571999990000"})
    assert response.status_code == 200
    assert "facebook.com" in response.content.decode()
    assert "dialog/oauth" in response.content.decode()


def test_start_missing_whatsapp_number_fails_honestly():
    client = Client()
    response = client.get("/api/oauth/facebook/start")
    assert response.status_code == 400


def test_start_fails_when_oauth_not_configured(settings):
    settings.FACEBOOK_OAUTH_CLIENT_ID = ""
    settings.FACEBOOK_OAUTH_REDIRECT_URI = ""
    client = Client()
    response = client.get("/api/oauth/facebook/start", {"whatsapp_number": "5571999990000"})
    assert response.status_code == 500


@responses.activate
def test_callback_exchanges_code_for_long_lived_token_and_persists_encrypted(settings):
    settings.FACEBOOK_OAUTH_CLIENT_ID = "client-id"
    settings.FACEBOOK_OAUTH_CLIENT_SECRET = "client-secret"
    settings.FACEBOOK_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/facebook/callback"
    settings.FACEBOOK_ADS_API_VERSION = "v21.0"

    client = Client()
    start_response = client.get("/api/oauth/facebook/start", {"whatsapp_number": "5571999990000"})
    state = re.search(r"state=([^&\"]+)", start_response.content.decode()).group(1)

    token_url = "https://graph.facebook.com/v21.0/oauth/access_token"
    # 1ª chamada (exchange_code): troca o authorization code por token curto.
    responses.add(responses.GET, token_url, json={"access_token": "short-lived-token", "token_type": "bearer"}, status=200)
    # 2ª chamada (exchange_for_long_lived_token): troca pelo token longo.
    responses.add(
        responses.GET, token_url,
        json={"access_token": "real-long-lived-token", "token_type": "bearer", "expires_in": 5184000},
        status=200,
    )

    callback_response = client.get("/api/oauth/facebook/callback", {"code": "auth-code-123", "state": state})
    assert callback_response.status_code == 200
    assert callback_response.json()["status"] == "connected"

    from core.models import Integration, User

    user = User.objects.get(whatsapp_number="5571999990000")
    integration = Integration.objects.get(user=user, provider="meta", name="facebook_ads")
    assert integration.status == Integration.Status.CONNECTED
    assert integration.auth_type == Integration.AuthType.OAUTH2
    assert integration.scopes == ["ads_read"]

    token = integration.oauth_token
    assert "real-long-lived-token" not in token.access_token_encrypted
    assert token.access_token == "real-long-lived-token"
    assert token.refresh_token == ""
    assert token.expires_at is not None


def test_callback_invalid_state_fails_honestly():
    client = Client()
    response = client.get("/api/oauth/facebook/callback", {"code": "x", "state": "invalid-state"})
    assert response.status_code == 400


def test_callback_facebook_error_param_fails_honestly():
    client = Client()
    response = client.get("/api/oauth/facebook/callback", {"error": "access_denied"})
    assert response.status_code == 400


@responses.activate
def test_callback_exchange_http_error_never_fakes_success(settings):
    settings.FACEBOOK_OAUTH_CLIENT_ID = "client-id"
    settings.FACEBOOK_OAUTH_CLIENT_SECRET = "client-secret"
    settings.FACEBOOK_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/facebook/callback"
    settings.FACEBOOK_ADS_API_VERSION = "v21.0"

    client = Client()
    start_response = client.get("/api/oauth/facebook/start", {"whatsapp_number": "5571999990000"})
    state = re.search(r"state=([^&\"]+)", start_response.content.decode()).group(1)

    responses.add(
        responses.GET, "https://graph.facebook.com/v21.0/oauth/access_token",
        json={"error": {"message": "Invalid authorization code", "code": 100}}, status=400,
    )

    callback_response = client.get("/api/oauth/facebook/callback", {"code": "bad-code", "state": state})
    assert callback_response.status_code == 502

    from core.models import Integration, User

    user = User.objects.get(whatsapp_number="5571999990000")
    assert not Integration.objects.filter(user=user, provider="meta", name="facebook_ads").exists()
