"""ApprovalService — controla quais operações exigem confirmação (§22, §33)."""
from __future__ import annotations

from core.tool_registry import registry


class ApprovalService:
    def requires_approval(self, tool_operation: str) -> bool:
        capability = registry.find_capability(tool_operation)
        if capability is None:
            # Ferramenta desconhecida: por segurança, tratamos como exigindo
            # aprovação em vez de assumir que é seguro executar (§38).
            return True
        return capability.requires_approval

    @staticmethod
    def is_affirmative(text: str) -> bool:
        normalized = text.strip().lower()
        return normalized in ("sim", "sim.", "confirmo", "confirmar", "pode", "pode sim", "ok", "yes")

    @staticmethod
    def is_negative(text: str) -> bool:
        normalized = text.strip().lower()
        return normalized in ("não", "nao", "não.", "nao.", "cancelar", "cancela", "no")
