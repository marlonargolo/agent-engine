"""
WhatsAppAdapter — canal de entrada/saída do agente (§11).

Importante (§11): o WhatsApp é a interface, não o banco de dados principal.
Este adapter só sabe enviar mensagens e checar saúde da configuração; a
recepção (webhook) vive em views.py e delega ao AgentEngine.
"""
from __future__ import annotations

import requests
from django.conf import settings

from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)
from integrations.whatsapp.client import WhatsAppAPIError, WhatsAppClient


class WhatsAppAdapter(IntegrationAdapter):
    provider = "meta"
    name = "whatsapp"

    def __init__(self, client: WhatsAppClient | None = None) -> None:
        self._client = client

    @property
    def _configured(self) -> bool:
        # Verificado a cada chamada (não em cache no __init__): este adapter
        # é um singleton de processo (registrado em integrations/apps.py),
        # então precisa refletir a configuração atual, não a do startup.
        return bool(settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)

    def _get_client(self) -> WhatsAppClient:
        if self._client is not None:
            return self._client
        return WhatsAppClient(
            access_token=settings.WHATSAPP_ACCESS_TOKEN,
            phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID,
            base_url=settings.WHATSAPP_GRAPH_BASE_URL,
            api_version=settings.WHATSAPP_API_VERSION,
        )

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="whatsapp.send",
                description="Envia uma mensagem de texto para o usuário no WhatsApp.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                parameters_schema={"to": "string", "body": "string"},
            ),
        ]

    def connect(self, user) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: WHATSAPP_ACCESS_TOKEN/WHATSAPP_PHONE_NUMBER_ID ausentes.",
            )
        return ToolResult.ok(source=self.name, operation="connect", data={"connected": True})

    def disconnect(self, user) -> ToolResult:
        return ToolResult.ok(source=self.name, operation="disconnect", data={"disconnected": True})

    def health_check(self, user) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="health_check",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: credenciais do WhatsApp Business não configuradas.",
            )
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="WhatsApp não está configurado nesta instalação.",
            )
        if operation == "send":
            return self._send(parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo WhatsAppAdapter.",
        )

    def _send(self, parameters: dict) -> ToolResult:
        to = parameters.get("to")
        body = parameters.get("body")
        if not to or not body:
            return ToolResult.fail(
                source=self.name,
                operation="send",
                code=ErrorCode.VALIDATION_ERROR,
                message="Parâmetros obrigatórios ausentes: 'to' e 'body'.",
            )
        try:
            response = self._get_client().send_text(to=to, body=body)
        except requests.exceptions.Timeout:
            return ToolResult.fail(
                source=self.name,
                operation="send",
                code=ErrorCode.TIMEOUT,
                message="Tempo esgotado ao tentar enviar mensagem via WhatsApp.",
            )
        except WhatsAppAPIError as exc:
            return ToolResult.fail(
                source=self.name,
                operation="send",
                code=ErrorCode.EXTERNAL_SERVICE_ERROR,
                message=f"Falha ao enviar mensagem via WhatsApp: {exc}",
            )
        message_id = None
        messages = response.get("messages") or []
        if messages:
            message_id = messages[0].get("id")
        return ToolResult.ok(
            source=self.name,
            operation="send",
            data={"message_id": message_id},
            metadata={"raw": response},
        )
