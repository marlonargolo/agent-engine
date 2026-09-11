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
            ToolCapability(
                name="whatsapp.send_image",
                description="Envia uma imagem (bytes) para o usuário no WhatsApp.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                parameters_schema={"to": "string", "image_bytes": "bytes", "mime_type": "string", "caption": "string"},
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
        if operation == "send_image":
            return self._send_image(parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo WhatsAppAdapter.",
        )

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        """
        Baixa uma mídia (imagem/áudio) recebida no WhatsApp pelo seu media id.

        Retorna (bytes, mime_type). Lança WhatsAppAPIError em caso de falha.
        Método direto (não uma capability/tool) — usado internamente pelo
        webhook (views.py) para processar imagens e áudios recebidos, nunca
        chamado pelo Claude como decisão de tool use.
        """
        client = self._get_client()
        media_info = client.get_media_url(media_id)
        media_url = media_info["url"]
        mime_type = media_info.get("mime_type", "application/octet-stream")
        content = client.download_media(media_url)
        return content, mime_type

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

    def _send_image(self, parameters: dict) -> ToolResult:
        to = parameters.get("to")
        image_bytes = parameters.get("image_bytes")
        mime_type = parameters.get("mime_type", "image/png")
        caption = parameters.get("caption", "")
        if not to or not image_bytes:
            return ToolResult.fail(
                source=self.name,
                operation="send_image",
                code=ErrorCode.VALIDATION_ERROR,
                message="Parâmetros obrigatórios ausentes: 'to' e 'image_bytes'.",
            )
        try:
            client = self._get_client()
            upload_response = client.upload_media(image_bytes, mime_type, filename="image")
            media_id = upload_response.get("id")
            if not media_id:
                return ToolResult.fail(
                    source=self.name,
                    operation="send_image",
                    code=ErrorCode.EXTERNAL_SERVICE_ERROR,
                    message="Upload de mídia não retornou um media id.",
                )
            response = client.send_image(to=to, media_id=media_id, caption=caption)
        except requests.exceptions.Timeout:
            return ToolResult.fail(
                source=self.name,
                operation="send_image",
                code=ErrorCode.TIMEOUT,
                message="Tempo esgotado ao tentar enviar imagem via WhatsApp.",
            )
        except WhatsAppAPIError as exc:
            return ToolResult.fail(
                source=self.name,
                operation="send_image",
                code=ErrorCode.EXTERNAL_SERVICE_ERROR,
                message=f"Falha ao enviar imagem via WhatsApp: {exc}",
            )
        message_id = None
        messages = response.get("messages") or []
        if messages:
            message_id = messages[0].get("id")
        return ToolResult.ok(
            source=self.name,
            operation="send_image",
            data={"message_id": message_id},
            metadata={"raw": response},
        )
