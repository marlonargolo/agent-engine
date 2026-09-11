"""
ClaudeProvider — Claude tratado como AIProvider (§13), não como Tool de ação.

Está registrado no ToolRegistry apenas por uniformidade de health check
(§36); suas capabilities NÃO são oferecidas a si mesmo como tool (ver
agent/executor, que filtra o prefixo "claude." da lista de tools do
Claude) — o AgentEngine chama `execute(user, "generate", ...)` diretamente.

Pesquisa na internet: usa a tool nativa `web_search` da Messages API do
Claude — roda no lado do servidor da Anthropic, sem cliente/adapter próprio
e sem credencial adicional (usa o mesmo ANTHROPIC_API_KEY). Habilitada por
padrão via ANTHROPIC_WEB_SEARCH_ENABLED; ver `_web_search_tool_definition`.
Documentação: https://docs.claude.com/en/docs/agents-and-tools/tool-use/web-search-tool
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

try:
    import anthropic
except ImportError:  # pragma: no cover — dependência declarada em requirements.txt
    anthropic = None


class ClaudeProvider(IntegrationAdapter):
    provider = "anthropic"
    name = "claude"

    def __init__(self, client=None) -> None:
        self._configured = bool(settings.ANTHROPIC_API_KEY)
        self._client = client
        self._model = settings.ANTHROPIC_MODEL
        self._web_search_enabled = settings.ANTHROPIC_WEB_SEARCH_ENABLED
        self._web_search_max_uses = settings.ANTHROPIC_WEB_SEARCH_MAX_USES

    def _get_client(self):
        if self._client is not None:
            return self._client
        if anthropic is None:
            raise RuntimeError("Pacote 'anthropic' não está instalado.")
        return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="claude.generate",
                description="Gera uma resposta usando o Claude, com suporte a tool use.",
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
                message="NOT_CONFIGURED: ANTHROPIC_API_KEY ausente.",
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
                message="NOT_CONFIGURED: ANTHROPIC_API_KEY ausente.",
            )
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if operation == "generate":
            return self._generate(parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo ClaudeProvider.",
        )

    def _generate(self, parameters: dict) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="generate",
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="Claude não está configurado nesta instalação (ANTHROPIC_API_KEY ausente).",
            )
        messages = parameters.get("messages", [])
        system = parameters.get("system", "")
        tools = list(parameters.get("tools") or [])
        if self._web_search_enabled:
            tools.append(self._web_search_tool_definition())
        max_tokens = parameters.get("max_tokens", 1024)

        try:
            kwargs = {"model": self._model, "max_tokens": max_tokens, "system": system, "messages": messages}
            if tools:
                kwargs["tools"] = tools
            response = self._get_client().messages.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 — mapeia qualquer falha da API de terceiros (§31)
            return ToolResult.fail(
                source=self.name,
                operation="generate",
                code=ErrorCode.EXTERNAL_SERVICE_ERROR,
                message=f"Falha ao chamar a API do Claude: {exc}",
            )

        content = [self._block_to_dict(block) for block in response.content]
        return ToolResult.ok(
            source=self.name,
            operation="generate",
            data={"content": content, "stop_reason": response.stop_reason, "id": response.id},
            metadata={"model": response.model},
        )

    def _web_search_tool_definition(self) -> dict:
        definition = {"type": "web_search_20260209", "name": "web_search"}
        if self._web_search_max_uses:
            definition["max_uses"] = self._web_search_max_uses
        return definition

    @staticmethod
    def _block_to_dict(block) -> dict:
        if block.type == "text":
            return {"type": "text", "text": block.text}
        if block.type == "tool_use":
            return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
        # Blocos de tools server-side (ex.: server_tool_use, web_search_tool_result)
        # e quaisquer outros tipos não tratados explicitamente acima: preserva o
        # payload completo do SDK. Necessário para ecoar corretamente de volta ao
        # Claude quando a resposta mistura web_search com uma tool_use nossa na
        # mesma rodada — reduzir para {"type": ...} perderia campos obrigatórios
        # (tool_use_id, content, citations) e quebraria a próxima chamada.
        if hasattr(block, "model_dump"):
            return block.model_dump()
        return {"type": block.type}
