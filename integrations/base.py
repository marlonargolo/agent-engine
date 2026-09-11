"""
Contrato base de integrações (§7, §35 da especificação).

Toda integração real (Gmail, Slack, Calendar, Claude, WhatsApp, Lovable)
deve implementar IntegrationAdapter. O núcleo do agente NUNCA importa uma
classe concreta diretamente — apenas depende dessa interface, descoberta
via ToolRegistry (core/tool_registry.py).
"""
from __future__ import annotations

import abc
import enum
from dataclasses import dataclass, field
from typing import Any


class RiskLevel(str, enum.Enum):
    """Níveis de risco de uma operação (§22)."""

    QUERY = "query"              # Nível 1 — consulta, executa automaticamente
    PREPARATION = "preparation"  # Nível 2 — prepara, não executa
    EXECUTION = "execution"      # Nível 3 — exige aprovação
    RECURRING_AUTOMATION = "recurring_automation"  # Nível 4


class ErrorCode(str, enum.Enum):
    """Códigos de erro estruturados (§27, §31)."""

    AUTH_ERROR = "AUTH_ERROR"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    RATE_LIMIT = "RATE_LIMIT"
    TIMEOUT = "TIMEOUT"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    INTEGRATION_UNAVAILABLE = "INTEGRATION_UNAVAILABLE"
    EXTERNAL_SERVICE_ERROR = "EXTERNAL_SERVICE_ERROR"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


@dataclass
class ToolError:
    code: ErrorCode
    message: str


@dataclass
class ToolResult:
    """
    Estrutura padronizada de resultado (§7).

    IMPORTANTE: `success` é a única fonte de verdade sobre se a operação
    funcionou. O agente NUNCA deve inferir sucesso a partir da ausência
    de exceção — apenas a partir deste campo explícito.
    """

    success: bool
    source: str
    operation: str
    data: Any = None
    metadata: dict = field(default_factory=dict)
    error: ToolError | None = None
    # Payloads binários (ex.: bytes de uma imagem gerada) que uma ferramenta
    # produz para entrega direta ao usuário (ex.: WhatsApp), nunca para o
    # modelo — por isso NÃO aparecem em as_dict(). Cada item:
    # {"bytes": b"...", "mime_type": "image/png", "caption": "..."}.
    attachments: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        payload = {
            "success": self.success,
            "source": self.source,
            "operation": self.operation,
            "data": self.data,
            "metadata": self.metadata,
        }
        if self.error:
            payload["error"] = {"code": self.error.code.value, "message": self.error.message}
        return payload

    @classmethod
    def ok(
        cls,
        source: str,
        operation: str,
        data: Any = None,
        metadata: dict | None = None,
        attachments: list[dict] | None = None,
    ) -> "ToolResult":
        return cls(
            success=True, source=source, operation=operation, data=data,
            metadata=metadata or {}, attachments=attachments or [],
        )

    @classmethod
    def fail(cls, source: str, operation: str, code: ErrorCode, message: str) -> "ToolResult":
        return cls(success=False, source=source, operation=operation, error=ToolError(code=code, message=message))


@dataclass
class ToolCapability:
    """Descreve uma operação que uma Tool oferece (§4, §29)."""

    name: str  # ex.: "gmail.search"
    description: str
    risk_level: RiskLevel
    requires_approval: bool
    required_scope: str | None = None
    parameters_schema: dict = field(default_factory=dict)


class IntegrationAdapter(abc.ABC):
    """Interface que toda integração concreta deve implementar (§35)."""

    provider: str  # ex.: "google"
    name: str      # ex.: "gmail"

    @abc.abstractmethod
    def connect(self, user) -> ToolResult:
        ...

    @abc.abstractmethod
    def disconnect(self, user) -> ToolResult:
        ...

    @abc.abstractmethod
    def health_check(self, user) -> ToolResult:
        ...

    @abc.abstractmethod
    def capabilities(self) -> list[ToolCapability]:
        ...

    @abc.abstractmethod
    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        """
        Executa uma operação. Implementações DEVEM:
          - nunca transformar uma falha em sucesso;
          - nunca inventar dados quando a fonte não responde;
          - retornar ErrorCode.NOT_SUPPORTED se a operação não existir
            oficialmente na plataforma (nunca simular).
        """
        ...
