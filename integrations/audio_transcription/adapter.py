"""
TranscriptionAdapter — transcrição de áudio para texto via API de voz da
OpenAI (Whisper), usada para que a IA (Claude) consiga entender mensagens
de voz recebidas pelo WhatsApp (§12).

A Messages API do Claude não aceita áudio como entrada — por isso a
transcrição usa a API de áudio da OpenAI (client.audio.transcriptions),
convertendo a fala em texto antes de repassar ao AgentEngine, que então
trata a transcrição como uma mensagem de texto comum.

Registrado no ToolRegistry apenas por uniformidade de health check (como o
ClaudeProvider) — não é oferecido a Claude como tool: é acionado
automaticamente pelo webhook do WhatsApp antes do turno do agente, nunca
por decisão do modelo (ver EXCLUDED_TOOL_PREFIXES em agent/executor).
"""
from __future__ import annotations

from django.conf import settings

from integrations.audio_transcription.client import TranscriptionAPIError, WhisperClient
from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)

_EXTENSION_BY_MIME_TYPE = {
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/amr": "amr",
    "audio/aac": "aac",
    "audio/wav": "wav",
    "audio/webm": "webm",
}


def _filename_for_mime_type(mime_type: str) -> str:
    base = (mime_type or "").split(";")[0].strip().lower()
    extension = _EXTENSION_BY_MIME_TYPE.get(base, "ogg")
    return f"audio.{extension}"


class TranscriptionAdapter(IntegrationAdapter):
    provider = "openai"
    name = "transcription"

    def __init__(self, client: WhisperClient | None = None) -> None:
        self._client = client

    @property
    def _configured(self) -> bool:
        # Verificado a cada chamada (não em cache no __init__): este adapter
        # é um singleton de processo (registrado em integrations/apps.py),
        # então precisa refletir a configuração atual, não a do startup.
        return bool(settings.OPENAI_API_KEY)

    def _get_client(self) -> WhisperClient:
        if self._client is not None:
            return self._client
        return WhisperClient(api_key=settings.OPENAI_API_KEY, model=settings.OPENAI_TRANSCRIPTION_MODEL)

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="transcription.transcribe",
                description="Transcreve um áudio para texto usando a API de voz da OpenAI.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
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
                message="NOT_CONFIGURED: credenciais de transcrição (OpenAI) não configuradas.",
            )
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if operation == "transcribe":
            return self._transcribe(parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo TranscriptionAdapter.",
        )

    def _transcribe(self, parameters: dict) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="transcribe",
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="Transcrição de áudio não está configurada nesta instalação (OPENAI_API_KEY ausente).",
            )
        audio_bytes = parameters.get("audio_bytes")
        if not audio_bytes:
            return ToolResult.fail(self.name, "transcribe", ErrorCode.VALIDATION_ERROR, "'audio_bytes' é obrigatório.")

        filename = _filename_for_mime_type(parameters.get("mime_type", ""))
        try:
            text = self._get_client().transcribe(audio_bytes, filename)
        except TranscriptionAPIError as exc:
            return ToolResult.fail(
                self.name, "transcribe", ErrorCode.EXTERNAL_SERVICE_ERROR, f"Falha ao transcrever áudio: {exc}"
            )
        return ToolResult.ok(self.name, "transcribe", data={"text": text})
