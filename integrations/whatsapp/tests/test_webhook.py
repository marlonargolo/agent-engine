"""Testes do webhook real do WhatsApp — verificação, assinatura, persistência."""
import hashlib
import hmac
import json

import pytest
import responses
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_verification_challenge_succeeds(settings):
    settings.WHATSAPP_VERIFY_TOKEN = "meu-token-secreto"
    client = Client()
    response = client.get(
        "/api/webhooks/whatsapp/",
        {"hub.mode": "subscribe", "hub.verify_token": "meu-token-secreto", "hub.challenge": "12345"},
    )
    assert response.status_code == 200
    assert response.content.decode() == "12345"


def test_verification_challenge_rejects_wrong_token(settings):
    settings.WHATSAPP_VERIFY_TOKEN = "correto"
    client = Client()
    response = client.get(
        "/api/webhooks/whatsapp/",
        {"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "12345"},
    )
    assert response.status_code == 403


def _signed_post(client, settings, body: dict):
    settings.WHATSAPP_APP_SECRET = "app-secret"
    raw = json.dumps(body).encode()
    signature = hmac.new(b"app-secret", raw, hashlib.sha256).hexdigest()
    return client.post(
        "/api/webhooks/whatsapp/", data=raw, content_type="application/json",
        HTTP_X_HUB_SIGNATURE_256=f"sha256={signature}",
    )


def test_incoming_message_rejected_without_valid_signature(settings):
    settings.WHATSAPP_APP_SECRET = "app-secret"
    client = Client()
    response = client.post(
        "/api/webhooks/whatsapp/", data=b"{}", content_type="application/json",
        HTTP_X_HUB_SIGNATURE_256="sha256=invalido",
    )
    assert response.status_code == 403


@responses.activate
def test_incoming_text_message_triggers_agent_and_sends_reply(settings, monkeypatch):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123456"
    settings.WHATSAPP_API_VERSION = "v21.0"

    # Substitui o AgentEngine usado pelo webhook por um fake determinístico —
    # o objetivo deste teste é validar o pipeline do webhook, não o LLM.
    from core.models import Message
    from integrations.whatsapp import views as views_module

    class FakeAgentEngine:
        pending_attachments: list = []

        def handle_inbound_text(self, user, conversation, text, external_message_id=None):
            Message.objects.create(
                conversation=conversation, direction=Message.Direction.INBOUND,
                raw_text=text, external_message_id=external_message_id,
            )
            reply = "Você não tem nada amanhã."
            Message.objects.create(conversation=conversation, direction=Message.Direction.OUTBOUND, raw_text=reply)
            return reply

    monkeypatch.setattr(views_module, "AgentEngine", FakeAgentEngine)

    responses.add(
        responses.POST,
        "https://graph.facebook.com/v21.0/123456/messages",
        json={"messages": [{"id": "wamid.123"}]},
        status=200,
    )

    body = {
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [{"from": "5571999990000", "id": "wamid.999", "type": "text", "text": {"body": "O que tenho amanhã?"}}]
                }
            }]
        }]
    }

    client = Client()
    response = _signed_post(client, settings, body)

    assert response.status_code == 200

    from core.models import Message, User

    user = User.objects.get(whatsapp_number="5571999990000")
    assert Message.objects.filter(conversation__user=user, direction="inbound", raw_text="O que tenho amanhã?").exists()
    assert Message.objects.filter(conversation__user=user, direction="outbound", raw_text="Você não tem nada amanhã.").exists()

    # confirma que a chamada real ao Graph API foi feita com o texto da resposta do agente
    sent_call = responses.calls[0]
    assert "amanh" in sent_call.request.body.decode()
    assert "Voc" in sent_call.request.body.decode()
