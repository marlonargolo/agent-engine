"""
ImageGenerationAdapter — geração de imagens via API de imagens da OpenAI,
oferecida ao Claude como tool: sempre que o usuário pedir para criar,
gerar ou desenhar uma imagem, o Claude decide chamar
`image_generation.generate` (§7) e a OpenAI assume essa tarefa específica.

A imagem gerada NUNCA é serializada de volta para o Claude via tool_result
(ToolResult.as_dict() não inclui `attachments`) — apenas um resumo leve
(mime_type, tamanho). Os bytes reais trafegam por `ToolResult.attachments`,
um canal separado que o AgentEngine repassa para o WhatsAppAdapter entregar
diretamente ao usuário. Ver agent/engine.py::pending_attachments.

Nível de risco: QUERY (não exige aprovação) — a imagem é um artefato
gerado e entregue dentro do próprio WhatsApp, não uma ação que altera
algo fora dele (§22 só exige confirmação para isso).
"""
from __future__ import annotations

from django.conf import settings

from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)
from integrations.image_generation.client import ImageGenerationAPIError, ImageGenerationClient


class ImageGenerationAdapter(IntegrationAdapter):
    provider = "openai"
    name = "image_generation"

    def __init__(self, client: ImageGenerationClient | None = None) -> None:
        self._client = client

    @property
    def _configured(self) -> bool:
        # Verificado a cada chamada (não em cache no __init__): este adapter
        # é um singleton de processo (registrado em integrations/apps.py),
        # então precisa refletir a configuração atual, não a do startup.
        return bool(settings.OPENAI_API_KEY)

    def _get_client(self) -> ImageGenerationClient:
        if self._client is not None:
            return self._client
        return ImageGenerationClient(api_key=settings.OPENAI_API_KEY, model=settings.OPENAI_IMAGE_MODEL)

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="image_generation.generate",
                description=(
                    "Gera uma imagem a partir de uma descrição em texto e a entrega ao usuário. "
                    "Use sempre que o usuário pedir para criar, gerar, desenhar ou ilustrar algo."
                ),
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "prompt": {
                            "type": "string",
                            "description": "Descrição detalhada da imagem a ser gerada.",
                        },
                    },
                    "required": ["prompt"],
                },
            ),
        ]

    def connect(self, user) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: OPENAI_API_KEY ausente.",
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
                message="NOT_CONFIGURED: credenciais de geração de imagem (OpenAI) não configuradas.",
            )
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if operation == "generate":
            return self._generate(parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo ImageGenerationAdapter.",
        )

    def _generate(self, parameters: dict) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="generate",
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="Geração de imagem não está configurada nesta instalação (OPENAI_API_KEY ausente).",
            )
        prompt = parameters.get("prompt")
        if not prompt:
            return ToolResult.fail(self.name, "generate", ErrorCode.VALIDATION_ERROR, "'prompt' é obrigatório.")

        try:
            image_bytes, mime_type = self._get_client().generate(prompt)
        except ImageGenerationAPIError as exc:
            return ToolResult.fail(
                self.name, "generate", ErrorCode.EXTERNAL_SERVICE_ERROR, f"Falha ao gerar imagem: {exc}"
            )

        return ToolResult.ok(
            source=self.name,
            operation="generate",
            data={"generated": True, "mime_type": mime_type, "size_bytes": len(image_bytes)},
            metadata={"prompt": prompt},
            attachments=[{"bytes": image_bytes, "mime_type": mime_type, "caption": prompt}],
        )
