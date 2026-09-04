"""
Cliente OAuth 2.0 real para Google (Calendar + Gmail) — §7, §9 da Fase 2.

Documentação oficial usada:
  - Authorization: https://developers.google.com/identity/protocols/oauth2/web-server
  - Token endpoint: https://oauth2.googleapis.com/token

Nenhuma chamada aqui é simulada: `exchange_code` e `refresh_access_token`
fazem POST real para o endpoint de token do Google.
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlencode

import requests
from django.conf import settings

AUTH_BASE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (não é um secret, é uma URL)

# Escopos mínimos necessários (§8, §12). Calendar e Gmail são solicitados
# juntos para simplificar o consentimento nesta fase, mas cada Integration
# (calendar / gmail) guarda seu próprio OAuthToken e valida seus próprios
# scopes antes de operar — nunca reutiliza cegamente um token de outro escopo.
SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "openid",
    "email",
]


class GoogleOAuthError(Exception):
    pass


def build_authorization_url(state: str) -> str:
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.GOOGLE_OAUTH_REDIRECT_URI:
        raise GoogleOAuthError(
            "GOOGLE_CLIENT_ID / GOOGLE_REDIRECT_URI não configurados. Ver GOOGLE.md."
        )
    params = {
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",  # necessário para receber refresh_token
        "prompt": "consent",       # força reemissão de refresh_token em reconexões
        "state": state,
    }
    return f"{AUTH_BASE_URL}?{urlencode(params)}"


def exchange_code(code: str) -> dict:
    """Troca o authorization code por access_token + refresh_token (chamada HTTP real)."""
    response = requests.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
            "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise GoogleOAuthError(f"Falha ao trocar code por token: HTTP {response.status_code} — {response.text[:300]}")
    return response.json()


def refresh_access_token(refresh_token: str) -> dict:
    """Renova o access_token usando o refresh_token (chamada HTTP real)."""
    response = requests.post(
        TOKEN_URL,
        data={
            "refresh_token": refresh_token,
            "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
            "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
            "grant_type": "refresh_token",
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise GoogleOAuthError(f"Falha ao renovar token: HTTP {response.status_code} — {response.text[:300]}")
    return response.json()


def token_expiry_from_expires_in(expires_in: int) -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(expires_in))
