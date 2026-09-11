"""
Resolução de token de acesso válido para integrações conectadas via Login
do Facebook (OAuth).

Diferente do fluxo do Google (integrations/google_oauth/token_service.py):
a Meta não emite um refresh_token para tokens de usuário — um token de
longa duração expirado não pode ser renovado silenciosamente com um
segredo guardado, só re-trocando um token AINDA válido antes de expirar
(ver client.py::exchange_for_long_lived_token). Por isso, quando o token
armazenado já expirou, a única opção honesta (§31 — nunca fingir sucesso)
é pedir para o usuário reconectar.
"""
from __future__ import annotations

import datetime as dt

from core.models import Integration
from integrations.models import OAuthToken


class NoValidTokenError(Exception):
    pass


def get_valid_access_token(user, tool_name: str) -> str:
    try:
        integration = Integration.objects.get(user=user, provider="meta", name=tool_name)
        token = integration.oauth_token
    except (Integration.DoesNotExist, OAuthToken.DoesNotExist) as exc:
        raise NoValidTokenError(f"Integração meta.{tool_name} não está conectada via Login do Facebook para este usuário.") from exc

    now = dt.datetime.now(dt.timezone.utc)
    if token.expires_at is not None and token.expires_at <= now + dt.timedelta(seconds=60):
        raise NoValidTokenError(
            "O token do Facebook expirou (ou está prestes a expirar) e não pode ser renovado "
            "automaticamente. Peça para o usuário reconectar em /api/oauth/facebook/start."
        )
    return token.access_token
