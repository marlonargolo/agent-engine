"""AuditService — registra toda ação do agente (§21, §25, §30 Fase 1/2).

Regra fundamental: nunca registrar secrets. Usa core.logging_filters.redact_mapping
para higienizar parameters_safe/result_safe antes de persistir.
"""
from __future__ import annotations

import datetime as dt

from core.logging_filters import redact_mapping
from .models import AuditLog


def audit_log(
    *,
    user,
    intent: str,
    tool: str,
    operation: str,
    status: str,
    parameters_safe: dict | None = None,
    result_safe: dict | None = None,
    error_code: str | None = None,
    requested_at: dt.datetime | None = None,
    approved_at: dt.datetime | None = None,
    executed_at: dt.datetime | None = None,
) -> AuditLog:
    now = dt.datetime.now(dt.timezone.utc)
    return AuditLog.objects.create(
        user=user,
        intent=intent,
        tool=tool,
        operation=operation,
        parameters_safe=redact_mapping(parameters_safe or {}),
        status=status,
        requested_at=requested_at or now,
        approved_at=approved_at,
        executed_at=executed_at or (now if status in ("success", "failed") else None),
        result_safe=redact_mapping(result_safe or {}),
        error_code=error_code,
    )
