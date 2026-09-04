"""Testes do webhook de eventos do Slack (canal bidirecional) — §9, §16 Fase 2."""
import hashlib
import hmac
import json
import time

import pytest
import responses
from django.test import Client

pytestmark = pytest.mark.django_db


def _signed_post(client, settings, body: dict, headers: dict | None = None):
    settings.SLACK_SIGNING_SECRET = "signing-secret"
    raw = json.dumps(body).encode()
    timestamp = str(int(time.time()))
    base = f"v0:{timestamp}:{raw.decode()}".encode()
    signature = "v0=" + hmac.new(b"signing-secret", base, hashlib.sha256).hexdigest()
    extra = {
        "HTTP_X_SLACK_REQUEST_TIMESTAMP": timestamp,
        "HTTP_X_SLACK_SIGNATURE": signature,
        **(headers or {}),
    }
    return client.post("/api/webhooks/slack/events", data=raw, content_type="application/json", **extra)


def _make_linked_user(team_id="T1", slack_user_id="U1", whatsapp_number="5571999990000"):
    from core.models import Integration, User
    from integrations.models import OAuthToken

    user = User.objects.create(whatsapp_number=whatsapp_number, display_name="Teste")
    integration = Integration.objects.create(
        user=user, provider="slack", name="slack",
        status=Integration.Status.CONNECTED, auth_type=Integration.AuthType.OAUTH2,
        external_account_id=f"{team_id}:{slack_user_id}",
    )
    token = OAuthToken(integration=integration)
    token.access_token = "xoxp-user-token"
    token.save()
    return user


def _make_workspace(team_id="T1", bot_token="xoxb-bot-token"):
    from integrations.models import SlackWorkspace

    workspace = SlackWorkspace(team_id=team_id, team_name="Meu Workspace")
    workspace.bot_access_token = bot_token
    workspace.save()
    return workspace


def test_url_verification_echoes_challenge(settings):
    settings.SLACK_SIGNING_SECRET = ""
    client = Client()
    response = client.post(
        "/api/webhooks/slack/events",
        data=json.dumps({"type": "url_verification", "challenge": "abc123"}),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json()["challenge"] == "abc123"


def test_rejects_invalid_signature(settings):
    settings.SLACK_SIGNING_SECRET = "signing-secret"
    client = Client()
    response = client.post(
        "/api/webhooks/slack/events",
        data=json.dumps({"type": "event_callback", "event": {}}),
        content_type="application/json",
        HTTP_X_SLACK_REQUEST_TIMESTAMP=str(int(time.time())),
        HTTP_X_SLACK_SIGNATURE="v0=invalido",
    )
    assert response.status_code == 403


@responses.activate
def test_dm_from_linked_user_triggers_agent_and_replies(settings, monkeypatch):
    user = _make_linked_user()
    _make_workspace()

    from integrations.slack import views as views_module

    class FakeAgentEngine:
        def handle_inbound_text(self, u, conversation, text, external_message_id=None):
            assert u == user
            assert conversation.channel == "slack"
            assert text == "oi, o que tenho amanhã?"
            return "Você não tem nada amanhã."

    monkeypatch.setattr(views_module, "AgentEngine", FakeAgentEngine)

    responses.add(responses.POST, "https://slack.com/api/chat.postMessage", json={"ok": True, "ts": "1.1"}, status=200)

    body = {
        "type": "event_callback",
        "team_id": "T1",
        "event": {
            "type": "message",
            "channel_type": "im",
            "user": "U1",
            "text": "oi, o que tenho amanhã?",
            "channel": "D1",
            "ts": "111.222",
        },
    }
    client = Client()
    response = _signed_post(client, settings, body)
    assert response.status_code == 200

    sent_call = responses.calls[0]
    sent_payload = json.loads(sent_call.request.body)
    assert sent_payload["channel"] == "D1"
    assert sent_payload["text"] == "Você não tem nada amanhã."
    assert sent_call.request.headers["Authorization"] == "Bearer xoxb-bot-token"


@responses.activate
def test_app_mention_from_linked_user_triggers_agent(settings, monkeypatch):
    user = _make_linked_user()
    _make_workspace()

    from integrations.slack import views as views_module

    class FakeAgentEngine:
        def handle_inbound_text(self, u, conversation, text, external_message_id=None):
            return "Nada agendado."

    monkeypatch.setattr(views_module, "AgentEngine", FakeAgentEngine)
    responses.add(responses.POST, "https://slack.com/api/chat.postMessage", json={"ok": True}, status=200)

    body = {
        "type": "event_callback",
        "team_id": "T1",
        "event": {"type": "app_mention", "user": "U1", "text": "<@B1> e amanhã?", "channel": "C1", "ts": "1.2"},
    }
    client = Client()
    response = _signed_post(client, settings, body)
    assert response.status_code == 200
    assert responses.calls[0].request is not None


@responses.activate
def test_message_from_unlinked_user_replies_with_connect_instructions_without_calling_agent(settings, monkeypatch):
    _make_workspace(team_id="T1")

    from integrations.slack import views as views_module

    called = []

    class FakeAgentEngine:
        def handle_inbound_text(self, *a, **kw):
            called.append(True)
            return "não deveria chegar aqui"

    monkeypatch.setattr(views_module, "AgentEngine", FakeAgentEngine)
    responses.add(responses.POST, "https://slack.com/api/chat.postMessage", json={"ok": True}, status=200)

    body = {
        "type": "event_callback",
        "team_id": "T1",
        "event": {"type": "message", "channel_type": "im", "user": "U-desconhecido", "text": "oi", "channel": "D2", "ts": "1.3"},
    }
    client = Client()
    response = _signed_post(client, settings, body)
    assert response.status_code == 200
    assert called == []

    sent_payload = json.loads(responses.calls[0].request.body)
    assert "conectada" in sent_payload["text"]


def test_own_bot_message_is_ignored(settings, monkeypatch):
    _make_linked_user()
    _make_workspace()

    from integrations.slack import views as views_module

    called = []
    monkeypatch.setattr(
        views_module,
        "AgentEngine",
        lambda: type("F", (), {"handle_inbound_text": lambda *a, **k: called.append(True)})(),
    )

    body = {
        "type": "event_callback",
        "team_id": "T1",
        "event": {"type": "message", "channel_type": "im", "user": "U1", "bot_id": "B1", "text": "eco", "channel": "D1", "ts": "1.4"},
    }
    client = Client()
    response = _signed_post(client, settings, body)
    assert response.status_code == 200
    assert called == []


def test_retry_is_acknowledged_without_reprocessing(settings, monkeypatch):
    _make_linked_user()
    _make_workspace()

    from integrations.slack import views as views_module

    called = []
    monkeypatch.setattr(
        views_module,
        "AgentEngine",
        lambda: type("F", (), {"handle_inbound_text": lambda *a, **k: called.append(True)})(),
    )

    body = {
        "type": "event_callback",
        "team_id": "T1",
        "event": {"type": "message", "channel_type": "im", "user": "U1", "text": "oi de novo", "channel": "D1", "ts": "1.5"},
    }
    client = Client()
    response = _signed_post(client, settings, body, headers={"HTTP_X_SLACK_RETRY_NUM": "1"})
    assert response.status_code == 200
    assert called == []
