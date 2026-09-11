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


def _media_payload(wa_id: str, message: dict, message_id: str = "wamid.media1") -> dict:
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
                            "contacts": [{"profile": {"name": "Marlon"}, "wa_id": wa_id}],
                            "messages": [{"from": wa_id, "id": message_id, **message}],
                        },
                    }
                ],
            }
        ],
    }


@pytest.mark.django_db
def test_receive_audio_message_transcribes_and_runs_agent_when_configured(settings, monkeypatch):
    settings.WHATSAPP_APP_SECRET = ""
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "1230470850152609"
    settings.OPENAI_API_KEY = "sk-test"

    sent = {}
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.send_text",
        lambda self, to, body, timeout=15.0: sent.update({"to": to, "body": body}) or {"messages": [{"id": "wamid.reply"}]},
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.get_media_url",
        lambda self, media_id, timeout=15.0: {"url": "https://graph.facebook.com/media123", "mime_type": "audio/ogg"},
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.download_media",
        lambda self, media_url, timeout=30.0: b"fake-audio-bytes",
    )
    monkeypatch.setattr(
        "integrations.audio_transcription.client.WhisperClient.transcribe",
        lambda self, audio_bytes, filename: "que horas é a reunião de amanhã?",
    )

    captured = {}

    def fake_handle_inbound_audio(self, user, conversation, transcription, external_message_id=None):
        captured["transcription"] = transcription
        return "Sua reunião é às 15h."

    monkeypatch.setattr("integrations.whatsapp.views.AgentEngine.handle_inbound_audio", fake_handle_inbound_audio)

    payload = _media_payload("5511999999999", {"type": "audio", "audio": {"id": "media123", "mime_type": "audio/ogg"}})
    client = Client()
    response = client.post(WEBHOOK_URL, data=json.dumps(payload).encode("utf-8"), content_type="application/json")

    assert response.status_code == 200
    assert captured["transcription"] == "que horas é a reunião de amanhã?"
    assert sent["body"] == "Sua reunião é às 15h."


@pytest.mark.django_db
def test_receive_image_message_sends_vision_content_to_agent(settings, monkeypatch):
    settings.WHATSAPP_APP_SECRET = ""
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "1230470850152609"

    sent = {}
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.send_text",
        lambda self, to, body, timeout=15.0: sent.update({"to": to, "body": body}) or {"messages": [{"id": "wamid.reply"}]},
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.get_media_url",
        lambda self, media_id, timeout=15.0: {"url": "https://graph.facebook.com/media456", "mime_type": "image/jpeg"},
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.download_media",
        lambda self, media_url, timeout=30.0: b"fake-image-bytes",
    )

    captured = {}

    def fake_handle_inbound_image(self, user, conversation, content_blocks, caption="", external_message_id=None):
        captured["content_blocks"] = content_blocks
        captured["caption"] = caption
        return "Essa é uma nota fiscal."

    monkeypatch.setattr("integrations.whatsapp.views.AgentEngine.handle_inbound_image", fake_handle_inbound_image)

    payload = _media_payload(
        "5511999999999",
        {"type": "image", "image": {"id": "media456", "mime_type": "image/jpeg", "caption": "quanto é isso?"}},
    )
    client = Client()
    response = client.post(WEBHOOK_URL, data=json.dumps(payload).encode("utf-8"), content_type="application/json")

    assert response.status_code == 200
    assert sent["body"] == "Essa é uma nota fiscal."
    assert captured["caption"] == "quanto é isso?"
    image_block = next(b for b in captured["content_blocks"] if b["type"] == "image")
    assert image_block["source"]["media_type"] == "image/jpeg"
    text_block = next(b for b in captured["content_blocks"] if b["type"] == "text")
    assert text_block["text"] == "quanto é isso?"


@pytest.mark.django_db
def test_receive_text_message_with_generated_image_delivers_image_not_text(settings, monkeypatch):
    """Quando o AgentEngine gera uma imagem (image_generation.generate) no
    turno, o webhook deve entregá-la como mensagem de imagem no WhatsApp
    (com a resposta do agente como legenda) — não como texto solto."""
    settings.WHATSAPP_APP_SECRET = ""
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "1230470850152609"

    sent = {"images": [], "texts": []}
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.upload_media",
        lambda self, file_bytes, mime_type, filename="file", timeout=30.0: {"id": "media-img-1"},
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.send_image",
        lambda self, to, media_id, caption="", timeout=15.0: (
            sent["images"].append({"to": to, "media_id": media_id, "caption": caption})
            or {"messages": [{"id": "wamid.img"}]}
        ),
    )
    monkeypatch.setattr(
        "integrations.whatsapp.client.WhatsAppClient.send_text",
        lambda self, to, body, timeout=15.0: (
            sent["texts"].append({"to": to, "body": body}) or {"messages": [{"id": "wamid.txt"}]}
        ),
    )

    def fake_handle_inbound_text(self, user, conversation, text, external_message_id=None):
        self.pending_attachments = [{"bytes": b"fake-png-bytes", "mime_type": "image/png"}]
        return "Aqui está a imagem que você pediu!"

    monkeypatch.setattr("integrations.whatsapp.views.AgentEngine.handle_inbound_text", fake_handle_inbound_text)

    body = json.dumps(_text_payload("5511999999999", "gera uma imagem de um gato astronauta")).encode("utf-8")
    client = Client()
    response = client.post(WEBHOOK_URL, data=body, content_type="application/json")

    assert response.status_code == 200
    assert sent["texts"] == []
    assert sent["images"] == [
        {"to": "5511999999999", "media_id": "media-img-1", "caption": "Aqui está a imagem que você pediu!"}
    ]
