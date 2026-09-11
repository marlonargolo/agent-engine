"""
Cliente OAuth 2.0 real para o Login do Facebook — alternativa ao
compartilhamento via Business Manager para um cliente conectar a própria
conta de anúncios, sem precisar de papel de desenvolvedor no nosso App
(ver FACEBOOK_ADS.md).

Documentação oficial usada:
  - Authorization: https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow
  - Token de longa duração: https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived

Diferença importante em relação ao Google: a Meta NÃO emite refresh_token
para tokens de usuário. O token de longa duração (~60 dias) só pode ser
renovado re-trocando um token ainda válido pelo endpoint de long-lived —
não há como renovar silenciosamente depois de expirado (ver token_service.py).
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlencode

import requests
from django.conf import settings

DIALOG_BASE_URL = "https://www.facebook.com"
GRAPH_BASE_URL = "https://graph.facebook.com"

SCOPES = ["ads_read"]


class FacebookOAuthError(Exception):
    pass


def build_authorization_url(state: str) -> str:
    if not settings.FACEBOOK_OAUTH_CLIENT_ID or not settings.FACEBOOK_OAUTH_REDIRECT_URI:
        raise FacebookOAuthError(
            "FACEBOOK_OAUTH_CLIENT_ID / FACEBOOK_OAUTH_REDIRECT_URI não configurados. Ver FACEBOOK_ADS.md."
        )
    params = {
        "client_id": settings.FACEBOOK_OAUTH_CLIENT_ID,
        "redirect_uri": settings.FACEBOOK_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": ",".join(SCOPES),
        "state": state,
    }
    return f"{DIALOG_BASE_URL}/{settings.FACEBOOK_ADS_API_VERSION}/dialog/oauth?{urlencode(params)}"


def exchange_code(code: str) -> dict:
    """Troca o authorization code por um access_token de curta duração."""
    response = requests.get(
        f"{GRAPH_BASE_URL}/{settings.FACEBOOK_ADS_API_VERSION}/oauth/access_token",
        params={
            "client_id": settings.FACEBOOK_OAUTH_CLIENT_ID,
            "client_secret": settings.FACEBOOK_OAUTH_CLIENT_SECRET,
            "redirect_uri": settings.FACEBOOK_OAUTH_REDIRECT_URI,
            "code": code,
        },
        timeout=15,
    )
    return _parse(response)


def exchange_for_long_lived_token(short_lived_token: str) -> dict:
    """Troca um token de curta duração por um de longa duração (~60 dias)."""
    response = requests.get(
        f"{GRAPH_BASE_URL}/{settings.FACEBOOK_ADS_API_VERSION}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": settings.FACEBOOK_OAUTH_CLIENT_ID,
            "client_secret": settings.FACEBOOK_OAUTH_CLIENT_SECRET,
            "fb_exchange_token": short_lived_token,
        },
        timeout=15,
    )
    return _parse(response)


def token_expiry_from_expires_in(expires_in: int | None) -> dt.datetime | None:
    if not expires_in:
        return None
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(expires_in))


def _parse(response: "requests.Response") -> dict:
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text}
    if response.status_code != 200 or "error" in payload:
        raise FacebookOAuthError(f"Facebook OAuth error HTTP {response.status_code}: {payload}")
    return payload
