"""
Memória do agente (§10, §23), separada em categorias.

Nesta fase (§23) implementamos:
    ConversationMemory  -> contexto recente de curto prazo
    OperationalMemory    -> tarefas/compromissos/pendências relevantes
    UserPreferences       -> preferências persistentes do usuário

Busca semântica / pgvector fica para uma fase posterior (§10.4, Etapa 10).
"""
import uuid

from django.db import models

from core.models import TimestampedModel, User, Conversation


class ConversationMemory(TimestampedModel):
    """Contexto de curto prazo de uma conversa (últimas intenções, ações
    pendentes, confirmações aguardadas). Não é permanente por padrão."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.OneToOneField(Conversation, on_delete=models.CASCADE, related_name="memory")
    last_intent = models.CharField(max_length=128, blank=True, null=True)
    pending_confirmation = models.JSONField(default=dict, blank=True)
    context_snapshot = models.JSONField(default=dict, blank=True)

    def __str__(self) -> str:
        return f"ConversationMemory({self.conversation_id})"


class OperationalMemory(TimestampedModel):
    """Memória operacional persistente: fatos relevantes sobre tarefas,
    compromissos e pendências que o agente deve lembrar entre conversas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="operational_memories")
    key = models.CharField(max_length=128)
    value = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=64, blank=True)  # ex.: "gmail", "calendar", "user_stated"
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "key")

    def __str__(self) -> str:
        return f"OperationalMemory({self.user_id}, {self.key})"


class UserPreferences(TimestampedModel):
    """Preferências persistentes (§10.3): horário preferido, tom, regras
    de auto-aprovação explicitamente configuradas pelo usuário."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")
    preferred_notification_hour = models.TimeField(null=True, blank=True)
    communication_tone = models.CharField(max_length=32, default="direct")  # direct, formal, casual
    auto_approval_rules = models.JSONField(default=list, blank=True)

    def __str__(self) -> str:
        return f"UserPreferences({self.user_id})"
