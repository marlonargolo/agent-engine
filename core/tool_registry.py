"""
ToolRegistry (§28, §29, §48) — registro central de ferramentas disponíveis.

O AgentEngine descobre ferramentas exclusivamente através deste registro.
Adicionar uma nova integração NUNCA deve exigir alterar o AgentEngine
(§48 — regra arquitetural para o futuro): basta implementar um
IntegrationAdapter e registrá-lo aqui.
"""
from __future__ import annotations

from integrations.base import IntegrationAdapter, ToolCapability, ToolResult
from integrations.base import ErrorCode


class ToolRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, IntegrationAdapter] = {}

    def register(self, adapter: IntegrationAdapter) -> None:
        self._adapters[adapter.name] = adapter

    def get(self, name: str) -> IntegrationAdapter | None:
        return self._adapters.get(name)

    def all_capabilities(self) -> list[ToolCapability]:
        caps: list[ToolCapability] = []
        for adapter in self._adapters.values():
            caps.extend(adapter.capabilities())
        return caps

    def find_capability(self, tool_operation: str) -> ToolCapability | None:
        """tool_operation no formato 'gmail.search'."""
        for cap in self.all_capabilities():
            if cap.name == tool_operation:
                return cap
        return None

    def health_check_all(self, user) -> dict:
        report = {}
        for name, adapter in self._adapters.items():
            report[name] = adapter.health_check(user).as_dict()
        return report

    def execute(self, user, tool_operation: str, parameters: dict) -> ToolResult:
        """
        tool_operation no formato '<tool>.<operation>', ex.: 'gmail.search'.
        """
        if "." not in tool_operation:
            return ToolResult.fail(
                source="tool_registry",
                operation=tool_operation,
                code=ErrorCode.VALIDATION_ERROR,
                message="Formato inválido de operação. Esperado '<tool>.<operacao>'.",
            )
        tool_name, operation = tool_operation.split(".", 1)
        adapter = self.get(tool_name)
        if adapter is None:
            return ToolResult.fail(
                source=tool_name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message=f"Ferramenta '{tool_name}' não está registrada.",
            )
        return adapter.execute(user, operation, parameters)


# Instância única do processo. Adapters concretos se registram em
# apps.py de cada integração (via AppConfig.ready()) para evitar
# import circular e permitir descoberta automática.
registry = ToolRegistry()
