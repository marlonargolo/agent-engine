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
