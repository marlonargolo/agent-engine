"""AuditLog (§25, §30) — todo o histórico de ações executadas pelo agente.

Regra fundamental: NUNCA registrar access_token, refresh_token, client_secret,
API key ou senha aqui — nem em parameters_safe, nem em result_safe.
A responsabilidade de "higienizar" esses campos é de quem escreve o log
(ver core.logging_filters.redact_mapping, usado pelo AuditService).
"""
import uuid

from django.db import models

from core.models import TimestampedModel, User


class AuditLog(TimestampedModel):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Solicitado"
        APPROVED = "approved", "Aprovado"
        REJECTED = "rejected", "Rejeitado"
        SUCCESS = "success", "Sucesso"
        FAILED = "failed", "Falhou"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="audit_logs")
    intent = models.CharField(max_length=128)
    tool = models.CharField(max_length=64)
    operation = models.CharField(max_length=128)
    parameters_safe = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    requested_at = models.DateTimeField()
    approved_at = models.DateTimeField(null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    result_safe = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(max_length=64, blank=True, null=True)

    class Meta:
        indexes = [models.Index(fields=["user", "tool", "requested_at"])]
        ordering = ["-requested_at"]

    def __str__(self) -> str:
        return f"AuditLog({self.tool}.{self.operation}, {self.status})"
