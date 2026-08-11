"""Task e TaskExecution (§26) — representam um plano do agente e sua execução."""
import uuid

from django.db import models

from core.models import TimestampedModel, User, Conversation


class Task(TimestampedModel):
    """Um plano gerado pelo AgentEngine para atender a uma solicitação (§9)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pendente"
        AWAITING_APPROVAL = "awaiting_approval", "Aguardando aprovação"
        AWAITING_INFO = "awaiting_info", "Aguardando informação do usuário"
        RUNNING = "running", "Em execução"
        COMPLETED = "completed", "Concluída"
        FAILED = "failed", "Falhou"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tasks")
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="tasks")
    intent = models.CharField(max_length=128)
    entities = models.JSONField(default=dict, blank=True)
    plan = models.JSONField(default=dict, blank=True)  # required_tools, steps, risk_level etc.
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
    idempotency_key = models.CharField(max_length=128, unique=True, null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self) -> str:
        return f"Task({self.intent}, {self.status})"


class TaskExecution(TimestampedModel):
    """Um passo concreto de execução de uma Task sobre uma Tool específica."""

    class Status(models.TextChoices):
        SUCCESS = "success", "Sucesso"
        FAILED = "failed", "Falhou"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="executions")
    tool = models.CharField(max_length=64)  # ex.: gmail.search
    parameters_safe = models.JSONField(default=dict, blank=True)  # nunca incluir secrets
    status = models.CharField(max_length=16, choices=Status.choices)
    result_safe = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(max_length=64, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)

    def __str__(self) -> str:
        return f"TaskExecution({self.tool}, {self.status})"
