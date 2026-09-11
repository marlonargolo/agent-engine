"""
Entidades centrais do domínio (§26, §27 da especificação):

    User
    Conversation
    Message
    Integration
    CredentialReference

Regra de segurança: CredentialReference NUNCA armazena o token em si.
O valor do secret vive em um secret manager externo (ou, em desenvolvimento,
em uma tabela separada e claramente sinalizada como insegura). Aqui guardamos
apenas uma referência opaca (ex.: nome do secret no Secret Manager).
"""
import uuid

from django.db import models


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class User(TimestampedModel):
    """Usuário do agente. Nesta fase, canal primário é o WhatsApp."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    whatsapp_number = models.CharField(max_length=32, unique=True)
    display_name = models.CharField(max_length=255, blank=True)
    timezone = models.CharField(max_length=64, default="America/Bahia")
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return self.display_name or self.whatsapp_number


class Conversation(TimestampedModel):
    """Uma sessão de conversa contínua com um usuário."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="conversations")
    channel = models.CharField(max_length=32, default="whatsapp")
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["user", "is_active"])]

    def __str__(self) -> str:
        return f"Conversation({self.id}) - {self.user}"


class Message(TimestampedModel):
    """Uma mensagem individual dentro de uma conversa (entrada ou saída)."""

    class Direction(models.TextChoices):
        INBOUND = "inbound", "Recebida do usuário"
        OUTBOUND = "outbound", "Enviada ao usuário"

    class ContentType(models.TextChoices):
        TEXT = "text", "Texto"
        AUDIO = "audio", "Áudio"
        IMAGE = "image", "Imagem"
        SYSTEM = "system", "Sistema"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    direction = models.CharField(max_length=16, choices=Direction.choices)
    content_type = models.CharField(max_length=16, choices=ContentType.choices, default=ContentType.TEXT)
    raw_text = models.TextField(blank=True)
    transcription = models.TextField(blank=True, null=True)
    external_message_id = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        indexes = [models.Index(fields=["conversation", "created_at"])]
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Message({self.direction}, {self.content_type})"


class Integration(TimestampedModel):
    """Uma integração conectada por um usuário (§27)."""

    class Status(models.TextChoices):
        CONNECTED = "connected", "Conectado"
        NOT_CONFIGURED = "not_configured", "Não configurado"
        DISCONNECTED = "disconnected", "Desconectado"
        ERROR = "error", "Erro"

    class AuthType(models.TextChoices):
        OAUTH2 = "oauth2", "OAuth 2.0"
        API_KEY = "api_key", "API Key"
        NONE = "none", "Nenhum"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="integrations")
    provider = models.CharField(max_length=64)  # google, slack, anthropic, lovable...
    name = models.CharField(max_length=64)  # gmail, calendar, slack, claude...
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.NOT_CONFIGURED)
    auth_type = models.CharField(max_length=32, choices=AuthType.choices, default=AuthType.NONE)
    scopes = models.JSONField(default=list, blank=True)
    # Identificador opaco da conta externa (ex.: Slack "<team_id>:<slack_user_id>"),
    # usado para resolver de volta a este User quando uma mensagem chega por um
    # canal que não é o WhatsApp (ex.: webhook de eventos do Slack). Vazio para
    # integrações que não precisam de mapeamento reverso (Gmail, Calendar...).
    external_account_id = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        unique_together = ("user", "provider", "name")
        indexes = [models.Index(fields=["provider", "external_account_id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "external_account_id"],
                condition=~models.Q(external_account_id=""),
                name="unique_provider_external_account_id",
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider}.{self.name} ({self.status})"


class CredentialReference(TimestampedModel):
    """
    Referência opaca a um segredo armazenado externamente.

    NUNCA adicionar um campo de texto puro para o token aqui. Esta tabela
    guarda apenas o identificador do secret no secret manager configurado
    (ex.: "projects/x/secrets/gmail-refresh-token-<user_id>").
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    integration = models.OneToOneField(Integration, on_delete=models.CASCADE, related_name="credential_reference")
    secret_manager_ref = models.CharField(max_length=512)
    expires_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"CredentialReference(integration={self.integration_id})"
