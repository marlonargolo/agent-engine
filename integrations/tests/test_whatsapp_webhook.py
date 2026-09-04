"""
Testes do webhook do WhatsApp (§11) usando o test client do Django.

O AgentEngine é substituído por um monkeypatch para nunca chamar a API
real do Claude a partir de um teste de webhook.
"""
import hashlib
import hmac
import json

import pytest
from django.test import Client
from django.urls import reverse

from core.models import Conversation, Message, User

WEBHOOK_URL = reverse("whatsapp-webhook")


def _text_payload(wa_id: str, text: str, message_id: str = "wamid.123", contact_name: str = "Marlon") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "1230470850152609"},
                            "contacts": [{"profile": {"name": contact_name}, "wa_id": wa_id}],
                            "messages": [
                                {"from": wa_id, "id": message_id, "type": "text", "text": {"body": text}}
                            ],
                        },
                    }
                ],
            }
        ],
    }


def test_verify_returns_challenge_with_correct_token(settings):
    settings.WHATSAPP_VERIFY_TOKEN = "meu-token-secreto"
    client = Client()
    response = client.get(WEBHOOK_URL, {"hub.mode": "subscribe", "hub.verify_token": "meu-token-secreto", "hub.challenge": "1234"})
    assert response.status_code == 200
    assert response.content == b"1234"


def test_verify_rejects_wrong_token(settings):
    settings.WHATSAPP_VERIFY_TOKEN = "meu-token-secreto"
    client = Client()
    response = client.get(WEBHOOK_URL, {"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "1234"})
    assert response.status_code == 403


def test_receive_rejects_invalid_signature(settings):
    settings.WHATSAPP_APP_SECRET = "app-secret"
    client = Client()
    body = json.dumps(_text_payload("5511999999999", "oi")).encode("utf-8")
    response = client.post(WEBHOOK_URL, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256="sha256=deadbeef")
    assert response.status_code == 403


@pytest.mark.django_db
def test_receive_accepts_valid_signature_and_processes_message(settings, monkeypatch):
    settings.WHATSAPP_APP_SECRET = "app-secret"
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "1230470850152609"

    monkeypatch.setattr(
        "integrations.whatsapp.views.AgentEngine.handle_inbound_text",
        lambda self, user, conversation, text, external_message_id=None: "resposta do agente",
    )

    sent = {}

    def fake_send_text(self, to, body, timeout=15.0):
        sent["to"] = to
        sent["body"] = body
        return {"messages": [{"id": "wamid.reply"}]}

    monkeypatch.setattr("integrations.whatsapp.client.WhatsAppClient.send_text", fake_send_text)

    body = json.dumps(_text_payload("5511999999999", "O que tenho amanhã?")).encode("utf-8")
    signature = hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()

    client = Client()
    response = client.post(
        WEBHOOK_URL, data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=f"sha256={signature}"
    )

    assert response.status_code == 200
    assert sent == {"to": "5511999999999", "body": "resposta do agente"}
    assert User.objects.filter(whatsapp_number="5511999999999").exists()


@pytest.mark.django_db
def test_receive_audio_message_is_honest_about_missing_transcription(settings, monkeypatch):
    settings.WHATSAPP_APP_SECRET = ""  # verificação desabilitada neste teste
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "1230470850152609"

    sent = {}

    def fake_send_text(self, to, body, timeout=15.0):
        sent["to"] = to
        sent["body"] = body
        return {"messages": [{"id": "wamid.reply"}]}

    monkeypatch.setattr("integrations.whatsapp.client.WhatsAppClient.send_text", fake_send_text)

    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "1230470850152609"},
                            "contacts": [{"profile": {"name": "Marlon"}, "wa_id": "5511999999999"}],
                            "messages": [
                                {
                                    "from": "5511999999999",
                                    "id": "wamid.audio1",
                                    "type": "audio",
                                    "audio": {"id": "media123", "mime_type": "audio/ogg"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    client = Client()
    response = client.post(WEBHOOK_URL, data=json.dumps(payload).encode("utf-8"), content_type="application/json")

    assert response.status_code == 200
    assert "transcrição" in sent["body"].lower()
    user = User.objects.get(whatsapp_number="5511999999999")
    conversation = Conversation.objects.get(user=user)
    assert Message.objects.filter(conversation=conversation, content_type=Message.ContentType.AUDIO).exists()
