"""
CalendarAdapter — integração com Google Calendar (§18, §12).

Nesta Etapa 1, ainda não implementamos o OAuth real (isso é Etapa 5 do
plano, §36). Por ora expomos o contrato completo com um modo "mock"
explícito, para que Agent Engine, Tool Registry e testes possam ser
validados de ponta a ponta sem depender de credenciais reais.

Quando NÃO configurado (sem client_id/secret), health_check() retorna
NOT_CONFIGURED de forma honesta — nunca finge estar conectado.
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


class CalendarAdapter(IntegrationAdapter):
    provider = "google"
    name = "calendar"

    def __init__(self, mock_mode: bool | None = None) -> None:
        # mock_mode explícito permite testes determinísticos sem rede.
        configured = bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)
        self.mock_mode = mock_mode if mock_mode is not None else not configured

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="calendar.list",
                description="Lista eventos em um intervalo de datas.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar.readonly",
            ),
            ToolCapability(
                name="calendar.get",
                description="Recupera um evento específico.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar.readonly",
            ),
            ToolCapability(
                name="calendar.create",
                description="Cria um novo evento.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
            ),
            ToolCapability(
                name="calendar.update",
                description="Atualiza um evento existente.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
            ),
            ToolCapability(
                name="calendar.delete",
                description="Exclui um evento existente.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
            ),
        ]

    def connect(self, user) -> ToolResult:
        if self.mock_mode:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="OAuth do Google Calendar ainda não configurado nesta instalação.",
            )
        # Implementação real do fluxo OAuth 2.0 entra na Etapa 5.
        raise NotImplementedError("OAuth real do Google Calendar será implementado na Etapa 5.")

    def disconnect(self, user) -> ToolResult:
        return ToolResult.ok(source=self.name, operation="disconnect", data={"disconnected": True})

    def health_check(self, user) -> ToolResult:
        if self.mock_mode:
            return ToolResult.fail(
                source=self.name,
                operation="health_check",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: credenciais do Google não configuradas.",
            )
        raise NotImplementedError("Health check real será implementado na Etapa 5.")

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if self.mock_mode:
            return self._execute_mock(operation, parameters)
        raise NotImplementedError("Execução real via Google Calendar API será implementada na Etapa 5.")

    # ------------------------------------------------------------------
    # Modo mock — usado em testes e enquanto o OAuth real não existe.
    # Nunca inventa dados "realistas" fora de um contexto de teste
    # explícito; usado apenas para validar o pipeline do agente.
    # ------------------------------------------------------------------
    def _execute_mock(self, operation: str, parameters: dict) -> ToolResult:
        if operation == "list":
            return ToolResult.ok(
                source=self.name,
                operation="list",
                data=[],
                metadata={"note": "mock_mode ativo — Google Calendar ainda não conectado", "count": 0},
            )
        if operation in ("create", "update", "delete", "get"):
            return ToolResult.fail(
                source=self.name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="Google Calendar não está conectado. Conecte a conta para executar esta ação.",
            )
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo CalendarAdapter.",
        )
