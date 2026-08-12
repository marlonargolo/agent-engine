"""EventReference (§26) — ponte entre eventos externos (Calendar/Gmail/Slack)
e o EventEngine (§42), usado para disparar comunicação proativa (§20, §41)."""
import uuid

from django.db import models

from core.models import TimestampedModel, User


class EventReference(TimestampedModel):
    """Referência a um evento externo relevante (ex.: evento de Calendar)
    que o EventEngine está monitorando para aplicar regras (lembretes etc.)."""

    class SourceTool(models.TextChoices):
        CALENDAR = "calendar", "Google Calendar"
        GMAIL = "gmail", "Gmail"
        SLACK = "slack", "Slack"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="event_references")
    source_tool = models.CharField(max_length=16, choices=SourceTool.choices)
    external_id = models.CharField(max_length=255)  # ex.: Google Calendar event id
    occurs_at = models.DateTimeField(null=True, blank=True)
    payload_safe = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = ("user", "source_tool", "external_id")
        indexes = [models.Index(fields=["source_tool", "occurs_at"])]

    def __str__(self) -> str:
        return f"EventReference({self.source_tool}, {self.external_id})"
