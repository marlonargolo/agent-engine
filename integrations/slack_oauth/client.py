"""
Cliente OAuth 2.0 real para Slack (§9, §15 Fase 2).

Documentação oficial usada:
  https://api.slack.com/authentication/oauth-v2
  Token exchange: POST https://slack.com/api/oauth.v2.access

Slack usa "user token" (xoxp-...) para operações em nome do usuário
(necessário para conversations.history/replies em canais que o app não é
membro, e para search.messages). Solicitamos user_scope para isso.

Além disso, solicitamos escopos de **bot** (`scope=`) para que a instalação
também emita um bot token (xoxb-...), necessário para o canal bidirecional:
receber eventos da Events API (mensagens diretas e menções ao bot) e
responder por chat.postMessage como o bot — ver integrations/slack/views.py
e SLACK.md ("Canal bidirecional").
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

# scope: token de bot (xoxb-) — usado apenas para o canal bidirecional
# (receber DMs/menções via Events API e responder como o bot). Deliberadamente
# restrito a DM + menção explícita, nunca "message.channels" — o bot não deve
# tentar responder a toda mensagem de todo canal em que está presente.
BOT_SCOPES = [
    "app_mentions:read",
    "im:history",
    "im:read",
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
        "scope": ",".join(BOT_SCOPES),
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
