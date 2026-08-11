"""Reminder e Routine (§21, §20) — agendamento de comunicação proativa."""
import uuid

from django.db import models

from core.models import TimestampedModel, User


class Reminder(TimestampedModel):
    """Um lembrete pontual, geralmente vinculado a um evento de calendário."""

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Agendado"
        SENT = "sent", "Enviado"
        CANCELLED = "cancelled", "Cancelado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reminders")
    message = models.TextField()
    trigger_at = models.DateTimeField()
    related_event_reference = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED)

    class Meta:
        indexes = [models.Index(fields=["status", "trigger_at"])]

    def __str__(self) -> str:
        return f"Reminder({self.trigger_at}, {self.status})"


class Routine(TimestampedModel):
    """Uma rotina recorrente (§21) — ex.: resumo diário às 8h."""

    class Frequency(models.TextChoices):
        DAILY = "daily", "Diária"
        WEEKLY = "weekly", "Semanal"
        MONTHLY = "monthly", "Mensal"
        CUSTOM_CRON = "custom_cron", "Cron customizado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="routines")
    action = models.CharField(max_length=128)  # ex.: "daily_summary"
    tools = models.JSONField(default=list, blank=True)
    frequency = models.CharField(max_length=16, choices=Frequency.choices)
    cron_expression = models.CharField(max_length=64, blank=True, null=True)
    time_of_day = models.TimeField(null=True, blank=True)
    timezone = models.CharField(max_length=64, default="America/Bahia")
    enabled = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"Routine({self.action}, {self.frequency})"
