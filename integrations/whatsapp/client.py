"""
Cliente HTTP fino para a WhatsApp Business Cloud API (Meta) (§11).

Este módulo NÃO conhece regras de negócio do agente — apenas encapsula as
chamadas HTTP. O WhatsAppAdapter (adapter.py) é quem traduz isso para o
contrato IntegrationAdapter/ToolResult.
"""
from __future__ import annotations

import requests


class WhatsAppAPIError(Exception):
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self.payload = payload
        super().__init__(f"WhatsApp API error {status_code}: {payload}")


class WhatsAppClient:
    def __init__(self, access_token: str, phone_number_id: str, base_url: str, api_version: str) -> None:
        self._access_token = access_token
        self._phone_number_id = phone_number_id
        self._base_url = base_url.rstrip("/")
        self._api_version = api_version

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._access_token}"}

    def _messages_url(self) -> str:
        return f"{self._base_url}/{self._api_version}/{self._phone_number_id}/messages"

    def send_text(self, to: str, body: str, timeout: float = 15.0) -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"body": body},
        }
        response = requests.post(self._messages_url(), json=payload, headers=self._headers(), timeout=timeout)
        return self._parse(response)

    def mark_as_read(self, message_id: str, timeout: float = 15.0) -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }
        response = requests.post(self._messages_url(), json=payload, headers=self._headers(), timeout=timeout)
        return self._parse(response)

    def send_image(self, to: str, media_id: str, caption: str = "", timeout: float = 15.0) -> dict:
        image_payload = {"id": media_id}
        if caption:
            image_payload["caption"] = caption
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "image",
            "image": image_payload,
        }
        response = requests.post(self._messages_url(), json=payload, headers=self._headers(), timeout=timeout)
        return self._parse(response)

    def upload_media(self, file_bytes: bytes, mime_type: str, filename: str = "file", timeout: float = 30.0) -> dict:
        url = f"{self._base_url}/{self._api_version}/{self._phone_number_id}/media"
        files = {"file": (filename, file_bytes, mime_type)}
        data = {"messaging_product": "whatsapp", "type": mime_type}
        response = requests.post(url, headers=self._headers(), files=files, data=data, timeout=timeout)
        return self._parse(response)

    def get_media_url(self, media_id: str, timeout: float = 15.0) -> dict:
        url = f"{self._base_url}/{self._api_version}/{media_id}"
        response = requests.get(url, headers=self._headers(), timeout=timeout)
        return self._parse(response)

    def download_media(self, media_url: str, timeout: float = 30.0) -> bytes:
        response = requests.get(media_url, headers=self._headers(), timeout=timeout)
        if response.status_code >= 400:
            raise WhatsAppAPIError(response.status_code, {"message": "falha ao baixar mídia"})
        return response.content

    @staticmethod
    def _parse(response: "requests.Response") -> dict:
        try:
            payload = response.json()
        except ValueError:
            payload = {"raw": response.text}
        if response.status_code >= 400:
            raise WhatsAppAPIError(response.status_code, payload)
        return payload
