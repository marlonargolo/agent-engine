"""
Serviço de obtenção de access_token válido, com refresh automático (§9).

Usado por CalendarAdapter e GmailAdapter — cada um busca o OAuthToken da
SUA PRÓPRIA Integration (provider=google, name=calendar|gmail), nunca
reaproveitando cegamente o token de outra integração (§8 da Fase 2).
"""
from __future__ import annotations

import datetime as dt
import logging

from core.models import Integration
from integrations.google_oauth.client import GoogleOAuthError, refresh_access_token, token_expiry_from_expires_in
from integrations.models import OAuthToken

logger = logging.getLogger("integrations")


class NoValidTokenError(Exception):
    pass


def get_valid_access_token(user, tool_name: str) -> str:
    """
    tool_name: 'calendar' ou 'gmail'.

    Retorna um access_token válido, renovando via refresh_token se estiver
    expirado ou perto de expirar. Nunca inventa ou reutiliza token de outra
    integração.
    """
    try:
        integration = Integration.objects.get(user=user, provider="google", name=tool_name)
        token = integration.oauth_token
    except (Integration.DoesNotExist, OAuthToken.DoesNotExist) as exc:
        raise NoValidTokenError(
            f"Integração google.{tool_name} não está conectada para este usuário."
        ) from exc

    now = dt.datetime.now(dt.timezone.utc)
    is_expiring = token.expires_at is None or token.expires_at <= now + dt.timedelta(seconds=60)

    if not is_expiring:
        return token.access_token

    if not token.refresh_token:
        raise NoValidTokenError(
            f"Access token de google.{tool_name} expirou e não há refresh_token disponível. "
            "É necessário reconectar a integração."
        )

    try:
        payload = refresh_access_token(token.refresh_token)
    except GoogleOAuthError as exc:
        integration.status = Integration.Status.ERROR
        integration.save(update_fields=["status", "updated_at"])
        raise NoValidTokenError(str(exc)) from exc

    token.access_token = payload["access_token"]
    if "expires_in" in payload:
        token.expires_at = token_expiry_from_expires_in(payload["expires_in"])
    # Google normalmente NÃO reenvia refresh_token em refreshes; preserva o atual.
    token.save(update_fields=["access_token_encrypted", "expires_at", "updated_at"])

    logger.info("google_oauth_token_refreshed", extra={"tool": tool_name, "user_id": str(user.id)})
    return token.access_token
