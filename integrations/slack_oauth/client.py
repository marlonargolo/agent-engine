"""
Cliente OAuth 2.0 real para Slack (§9, §15 Fase 2).

Documentação oficial usada:
  https://api.slack.com/authentication/oauth-v2
  Token exchange: POST https://slack.com/api/oauth.v2.access

Slack usa "user token" (xoxp-...) para operações em nome do usuário
(necessário para conversations.history/replies em canais que o app não é
membro, e para search.messages). Solicitamos user_scope para isso.
"""
from __future__ import annotations

from urllib.parse import urlencode

import requests
from django.conf import settings

AUTH_BASE_URL = "https://slack.com/oauth/v2/authorize"
TOKEN_URL = "https://slack.com/api/oauth.v2.access"  # noqa: S105

# user_scope: token de usuário (xoxp-) — necessário para search.messages e
# leitura de conversas privadas em nome do usuário (§15).
USER_SCOPES = [
    "channels:history",
    "channels:read",
    "groups:history",
    "groups:read",
    "im:history",
    "im:read",
    "mpim:history",
    "search:read",
    "chat:write",
]


class SlackOAuthError(Exception):
    pass


def build_authorization_url(state: str) -> str:
    if not settings.SLACK_CLIENT_ID or not settings.SLACK_OAUTH_REDIRECT_URI:
        raise SlackOAuthError("SLACK_CLIENT_ID / SLACK_REDIRECT_URI não configurados. Ver SLACK.md.")
    params = {
        "client_id": settings.SLACK_CLIENT_ID,
        "redirect_uri": settings.SLACK_OAUTH_REDIRECT_URI,
        "user_scope": ",".join(USER_SCOPES),
        "state": state,
    }
    return f"{AUTH_BASE_URL}?{urlencode(params)}"


def exchange_code(code: str) -> dict:
    response = requests.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.SLACK_CLIENT_ID,
            "client_secret": settings.SLACK_CLIENT_SECRET,
            "redirect_uri": settings.SLACK_OAUTH_REDIRECT_URI,
        },
        timeout=15,
    )
    payload = response.json()
    if response.status_code != 200 or not payload.get("ok"):
        raise SlackOAuthError(f"Falha ao trocar code por token: {payload.get('error', response.text[:300])}")
    return payload
