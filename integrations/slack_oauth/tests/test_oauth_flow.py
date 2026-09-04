"""Testes do fluxo OAuth real do Slack (§9, §15 Fase 2)."""
import re

import pytest
import responses
from django.test import Client

pytestmark = pytest.mark.django_db


@responses.activate
def test_callback_persists_user_token_encrypted(settings):
    settings.SLACK_CLIENT_ID = "slack-client-id"
    settings.SLACK_CLIENT_SECRET = "slack-client-secret"
    settings.SLACK_OAUTH_REDIRECT_URI = "https://example.com/api/oauth/slack/callback"

    client = Client()
    start_response = client.get("/api/oauth/slack/start", {"whatsapp_number": "5571999990000"})
    state = re.search(r"state=([^&\"]+)", start_response.content.decode()).group(1)

    responses.add(
        responses.POST,
        "https://slack.com/api/oauth.v2.access",
        json={
            "ok": True,
            "access_token": "xoxb-real-bot-token",
            "bot_user_id": "B1",
            "team": {"id": "T1", "name": "Meu Workspace"},
            "authed_user": {"id": "U1", "access_token": "xoxp-real-user-token", "scope": "search:read,channels:history"},
        },
        status=200,
    )

    callback_response = client.get("/api/oauth/slack/callback", {"code": "code-123", "state": state})
    assert callback_response.status_code == 200
    assert callback_response.json()["team"] == "Meu Workspace"

    from core.models import Integration, User
    from integrations.models import SlackWorkspace

    user = User.objects.get(whatsapp_number="5571999990000")
    integration = Integration.objects.get(user=user, provider="slack", name="slack")
    token = integration.oauth_token

    assert "xoxp-real-user-token" not in token.access_token_encrypted
    assert token.access_token == "xoxp-real-user-token"
    assert integration.external_account_id == "T1:U1"

    # o bot token (xoxb-) é por workspace — usado pelo webhook de eventos
    # (integrations/slack/views.py) para responder mensagens automaticamente.
    workspace = SlackWorkspace.objects.get(team_id="T1")
    assert workspace.bot_access_token == "xoxb-real-bot-token"
    assert "xoxb-real-bot-token" not in workspace.bot_access_token_encrypted


@responses.activate
def test_callback_fails_honestly_when_no_user_token_returned(settings):
    settings.SLACK_CLIENT_ID = "id"
    settings.SLACK_CLIENT_SECRET = "secret"
    settings.SLACK_OAUTH_REDIRECT_URI = "https://example.com/cb"

    client = Client()
    start_response = client.get("/api/oauth/slack/start", {"whatsapp_number": "5571988887777"})
    state = re.search(r"state=([^&\"]+)", start_response.content.decode()).group(1)

    responses.add(responses.POST, "https://slack.com/api/oauth.v2.access", json={"ok": True, "authed_user": {}}, status=200)
    response = client.get("/api/oauth/slack/callback", {"code": "c", "state": state})
    assert response.status_code == 502
