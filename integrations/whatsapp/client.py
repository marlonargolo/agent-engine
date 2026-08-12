"""
Cliente REAL da WhatsApp Business Cloud API (Meta) — §4, §10 Fase 2.

Documentação oficial usada:
  https://developers.facebook.com/docs/whatsapp/cloud-api/reference/messages

Envia mensagens de texto via POST real ao Graph API. Nenhuma simulação.
"""
from __future__ import annotations

import logging

import requests
from django.conf import settings

logger = logging.getLogger("integrations")


class WhatsAppError(Exception):
    pass


def _graph_url(path: str) -> str:
    version = settings.WHATSAPP_API_VERSION
    return f"https://graph.facebook.com/{version}/{path}"


def send_text_message(to: str, body: str) -> dict:
    """
    Envia mensagem de texto real via WhatsApp Cloud API.

    `to` deve estar no formato E.164 sem '+' (ex.: '5571999999999').
    """
    if not settings.WHATSAPP_ACCESS_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        raise WhatsAppError(
            "WHATSAPP_ACCESS_TOKEN / WHATSAPP_PHONE_NUMBER_ID não configurados. Ver WHATSAPP.md."
        )

    url = _graph_url(f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages")
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body[:4096]},  # limite da API
    }
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=15,
    )
    if response.status_code != 200:
        logger.error("whatsapp_send_failed", extra={"status": response.status_code})
        raise WhatsAppError(f"Falha ao enviar mensagem: HTTP {response.status_code} — {response.text[:300]}")
    return response.json()


def download_media(media_id: str) -> bytes:
    """Baixa um arquivo de mídia (ex.: áudio) do WhatsApp — §11."""
    if not settings.WHATSAPP_ACCESS_TOKEN:
        raise WhatsAppError("WHATSAPP_ACCESS_TOKEN não configurado.")

    meta_response = requests.get(
        _graph_url(media_id),
        headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"},
        timeout=15,
    )
    if meta_response.status_code != 200:
        raise WhatsAppError(f"Falha ao obter metadados de mídia: HTTP {meta_response.status_code}")
    media_url = meta_response.json().get("url")
    if not media_url:
        raise WhatsAppError("Metadados de mídia não retornaram uma URL.")

    file_response = requests.get(
        media_url, headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"}, timeout=30
    )
    if file_response.status_code != 200:
        raise WhatsAppError(f"Falha ao baixar mídia: HTTP {file_response.status_code}")
    return file_response.content
