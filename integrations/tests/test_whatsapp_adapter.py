"""Testes do WhatsAppAdapter (§11, §31) — sem chamadas de rede reais."""
import pytest

from integrations.base import ErrorCode
from integrations.whatsapp.adapter import WhatsAppAdapter
from integrations.whatsapp.client import WhatsAppAPIError


class _FakeClient:
    def __init__(self, response=None, error: WhatsAppAPIError | None = None):
        self._response = response
        self._error = error
        self.sent = None

    def send_text(self, to, body):
        self.sent = {"to": to, "body": body}
        if self._error:
            raise self._error
        return self._response


def test_health_check_not_configured_when_credentials_missing(settings):
    settings.WHATSAPP_ACCESS_TOKEN = ""
    settings.WHATSAPP_PHONE_NUMBER_ID = ""
    adapter = WhatsAppAdapter()
    result = adapter.health_check(user=None)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_send_success_returns_message_id(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    client = _FakeClient(response={"messages": [{"id": "wamid.abc"}]})
    adapter = WhatsAppAdapter(client=client)

    result = adapter.execute(user=None, operation="send", parameters={"to": "5511999999999", "body": "Olá"})

    assert result.success is True
    assert result.data["message_id"] == "wamid.abc"
    assert client.sent == {"to": "5511999999999", "body": "Olá"}


def test_send_missing_parameters_never_fakes_success(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    adapter = WhatsAppAdapter(client=_FakeClient())

    result = adapter.execute(user=None, operation="send", parameters={"to": "5511999999999"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_send_api_error_maps_to_external_service_error(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    client = _FakeClient(error=WhatsAppAPIError(400, {"error": {"message": "Invalid parameter"}}))
    adapter = WhatsAppAdapter(client=client)

    result = adapter.execute(user=None, operation="send", parameters={"to": "5511999999999", "body": "Olá"})

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR


def test_execute_unsupported_operation(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    adapter = WhatsAppAdapter(client=_FakeClient())

    result = adapter.execute(user=None, operation="delete_all_history", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_execute_fails_honestly_when_not_configured(settings):
    settings.WHATSAPP_ACCESS_TOKEN = ""
    settings.WHATSAPP_PHONE_NUMBER_ID = ""
    adapter = WhatsAppAdapter()

    result = adapter.execute(user=None, operation="send", parameters={"to": "x", "body": "y"})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


class _FakeMediaClient:
    def __init__(self, upload_response=None, send_response=None, error: WhatsAppAPIError | None = None):
        self._upload_response = upload_response
        self._send_response = send_response
        self._error = error
        self.uploaded = None
        self.sent_image = None

    def upload_media(self, file_bytes, mime_type, filename="file"):
        self.uploaded = {"bytes": file_bytes, "mime_type": mime_type, "filename": filename}
        if self._error:
            raise self._error
        return self._upload_response

    def send_image(self, to, media_id, caption=""):
        self.sent_image = {"to": to, "media_id": media_id, "caption": caption}
        if self._error:
            raise self._error
        return self._send_response


def test_send_image_success_uploads_then_sends(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    client = _FakeMediaClient(
        upload_response={"id": "media-999"},
        send_response={"messages": [{"id": "wamid.img1"}]},
    )
    adapter = WhatsAppAdapter(client=client)

    result = adapter.execute(
        user=None, operation="send_image",
        parameters={"to": "5511999999999", "image_bytes": b"fake-png", "mime_type": "image/png", "caption": "olha só"},
    )

    assert result.success is True
    assert result.data["message_id"] == "wamid.img1"
    assert client.uploaded == {"bytes": b"fake-png", "mime_type": "image/png", "filename": "image"}
    assert client.sent_image == {"to": "5511999999999", "media_id": "media-999", "caption": "olha só"}


def test_send_image_missing_parameters_never_fakes_success(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    adapter = WhatsAppAdapter(client=_FakeMediaClient())

    result = adapter.execute(user=None, operation="send_image", parameters={"to": "5511999999999"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_send_image_upload_failure_maps_to_external_service_error(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    client = _FakeMediaClient(error=WhatsAppAPIError(400, {"error": {"message": "bad file"}}))
    adapter = WhatsAppAdapter(client=client)

    result = adapter.execute(
        user=None, operation="send_image",
        parameters={"to": "5511999999999", "image_bytes": b"fake-png", "mime_type": "image/png"},
    )

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR


def test_send_image_upload_without_media_id_fails_honestly(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "123"
    client = _FakeMediaClient(upload_response={})
    adapter = WhatsAppAdapter(client=client)

    result = adapter.execute(
        user=None, operation="send_image",
        parameters={"to": "5511999999999", "image_bytes": b"fake-png", "mime_type": "image/png"},
    )

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR
