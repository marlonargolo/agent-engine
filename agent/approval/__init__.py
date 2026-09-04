"""
ApprovalService (§22, §23) — implementa os níveis de risco: ações de
execução (nível 3) nunca são disparadas automaticamente; ficam pendentes em
ConversationMemory.pending_confirmation até o usuário confirmar ou recusar.
"""
from __future__ import annotations

from django.utils import timezone as django_timezone

from audit.models import AuditLog
from core.logging_filters import redact_mapping
from core.tool_registry import registry as tool_registry
from integrations.base import ToolResult
from memory.models import ConversationMemory

_AFFIRMATIVE = {
    "sim", "s", "yes", "y", "pode", "podes", "confirmo", "confirmar", "confirmado",
    "ok", "okay", "manda", "envia", "envie", "isso", "correto", "afirmativo", "positivo",
}
_NEGATIVE = {
    "não", "nao", "n", "no", "cancela", "cancelar", "cancele", "para", "pare",
    "esquece", "negativo", "deixa",
}


def classify_confirmation_reply(text: str) -> bool | None:
    """Interpreta uma resposta como afirmativa (True), negativa (False) ou
    ambígua (None) — heurística simples e determinística, sem depender do
    Claude, para que a confirmação de ações sensíveis nunca dependa de uma
    interpretação de IA que possa variar (§22)."""
    normalized = text.strip().lower().rstrip(".!")
    tokens = set(normalized.split())
    if normalized in _AFFIRMATIVE or tokens & _AFFIRMATIVE:
        return True
    if normalized in _NEGATIVE or tokens & _NEGATIVE:
        return False
    return None


def create_audit_entry(user, *, intent: str, tool: str, operation: str, parameters: dict,
                        status: str, result: ToolResult | None = None) -> AuditLog:
    return AuditLog.objects.create(
        user=user,
        intent=intent,
        tool=tool,
        operation=operation,
        parameters_safe=redact_mapping(parameters or {}),
        status=status,
        requested_at=django_timezone.now(),
        executed_at=django_timezone.now() if result is not None else None,
        result_safe=redact_mapping(result.as_dict()) if result is not None else {},
        error_code=result.error.code.value if result is not None and result.error else None,
    )


def request_approval(conversation, *, tool_operation: str, parameters: dict, description: str,
                      audit_log: AuditLog) -> None:
    memory, _ = ConversationMemory.objects.get_or_create(conversation=conversation)
    memory.pending_confirmation = {
        "tool_operation": tool_operation,
        "parameters": parameters,
        "description": description,
        "audit_log_id": str(audit_log.id),
    }
    memory.last_intent = tool_operation
    memory.save(update_fields=["pending_confirmation", "last_intent", "updated_at"])


def resolve_pending_confirmation(user, conversation, memory: ConversationMemory, reply_text: str) -> str:
    """Processa a resposta do usuário a uma confirmação pendente. Retorna o
    texto de resposta a ser enviado pelo WhatsApp."""
    pending = memory.pending_confirmation
    decision = classify_confirmation_reply(reply_text)

    if decision is None:
        description = pending.get("description", pending.get("tool_operation"))
        return (
            f"Não entendi sua resposta. Confirma a ação a seguir?\n\n{description}\n\n"
            "Responda 'sim' para confirmar ou 'não' para cancelar."
        )

    tool_operation = pending["tool_operation"]
    parameters = pending.get("parameters", {})
    audit_log_id = pending.get("audit_log_id")
    audit_log = AuditLog.objects.filter(id=audit_log_id).first() if audit_log_id else None

    memory.pending_confirmation = {}
    memory.save(update_fields=["pending_confirmation", "updated_at"])

    if not decision:
        if audit_log:
            audit_log.status = AuditLog.Status.REJECTED
            audit_log.save(update_fields=["status", "updated_at"])
        return "Ok, não vou realizar essa ação."

    result = tool_registry.execute(user, tool_operation, parameters)

    if audit_log:
        audit_log.status = AuditLog.Status.SUCCESS if result.success else AuditLog.Status.FAILED
        audit_log.executed_at = django_timezone.now()
        audit_log.result_safe = redact_mapping(result.as_dict())
        audit_log.error_code = result.error.code.value if result.error else None
        audit_log.save(update_fields=["status", "executed_at", "result_safe", "error_code", "updated_at"])
    else:
        create_audit_entry(
            user, intent=tool_operation, tool=tool_operation.split(".")[0], operation=tool_operation,
            parameters=parameters, status=AuditLog.Status.SUCCESS if result.success else AuditLog.Status.FAILED,
            result=result,
        )

    if result.success:
        return f"Pronto, ação realizada com sucesso ({tool_operation})."
    error_message = result.error.message if result.error else "Erro desconhecido."
    return f"Não consegui concluir essa ação. {error_message}"
