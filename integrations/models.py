"""
OAuthToken — armazenamento seguro de tokens OAuth (§9, §28 da Fase 2).

access_token e refresh_token NUNCA são gravados em texto puro: os campos
*_encrypted guardam o valor cifrado (core.crypto) e as properties
`access_token` / `refresh_token` fazem a decifragem sob demanda, em memória,
sem nunca persistir ou logar o valor puro.
"""
import uuid

from django.db import models

from core.crypto import decrypt, encrypt
from core.models import Integration, TimestampedModel


class OAuthToken(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    integration = models.OneToOneField(Integration, on_delete=models.CASCADE, related_name="oauth_token")
    access_token_encrypted = models.TextField()
    refresh_token_encrypted = models.TextField(blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.JSONField(default=list, blank=True)

    def __str__(self) -> str:
        return f"OAuthToken(integration={self.integration_id})"

    @property
    def access_token(self) -> str:
        return decrypt(self.access_token_encrypted)

    @access_token.setter
    def access_token(self, value: str) -> None:
        self.access_token_encrypted = encrypt(value)

    @property
    def refresh_token(self) -> str:
        return decrypt(self.refresh_token_encrypted) if self.refresh_token_encrypted else ""

    @refresh_token.setter
    def refresh_token(self, value: str) -> None:
        self.refresh_token_encrypted = encrypt(value) if value else ""


class SlackWorkspace(TimestampedModel):
    """
    Instalação do app Slack em um workspace (§9, §16 Fase 2 — canal bidirecional).

    O bot token (xoxb-) é emitido uma vez por workspace no Slack — não por
    usuário conectado — então fica separado do OAuthToken (que guarda o user
    token xoxp- de cada pessoa que conectou sua conta). É usado para receber
    eventos da Events API e responder via chat.postMessage como o bot, mesmo
    quando quem escreveu não tem (ou ainda não fez) sua própria conexão OAuth.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team_id = models.CharField(max_length=32, unique=True)
    team_name = models.CharField(max_length=255, blank=True, default="")
    bot_user_id = models.CharField(max_length=32, blank=True, default="")
    bot_access_token_encrypted = models.TextField()

    def __str__(self) -> str:
        return f"SlackWorkspace({self.team_id}, {self.team_name})"

    @property
    def bot_access_token(self) -> str:
        return decrypt(self.bot_access_token_encrypted)

    @bot_access_token.setter
    def bot_access_token(self, value: str) -> None:
        self.bot_access_token_encrypted = encrypt(value)
