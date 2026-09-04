"""Endpoints OAuth reais do Slack — §9, §15 Fase 2."""
from __future__ import annotations

import logging
import secrets

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from core.models import Integration, User
from integrations.models import OAuthToken, SlackWorkspace
from integrations.slack_oauth.client import SlackOAuthError, build_authorization_url, exchange_code

logger = logging.getLogger("integrations")

STATE_TTL = 600


@require_http_methods(["GET"])
def slack_oauth_start(request: HttpRequest) -> HttpResponse:
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return JsonResponse({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)

    state = secrets.token_urlsafe(24)
    # Guardado no cache compartilhado (Redis), não em memória do processo —
    # um deploy com múltiplos workers pode receber o callback em um worker
    # diferente do que atendeu o start (mesmo padrão do google_oauth).
    cache.set(f"slack_oauth_state:{state}", whatsapp_number, timeout=STATE_TTL)

    try:
        url = build_authorization_url(state)
    except SlackOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=500)
    return HttpResponse(f'<a href="{url}">Conectar Slack</a>', content_type="text/html")


@require_http_methods(["GET"])
def slack_oauth_callback(request: HttpRequest) -> JsonResponse:
    code = request.GET.get("code")
    state = request.GET.get("state")
    error = request.GET.get("error")

    if error:
        return JsonResponse({"error": f"Slack retornou erro: {error}"}, status=400)

    whatsapp_number = cache.get(f"slack_oauth_state:{state}") if state else None
    if not code or not whatsapp_number:
        return JsonResponse({"error": "state inválido ou ausente"}, status=400)
    cache.delete(f"slack_oauth_state:{state}")

    user, _ = User.objects.get_or_create(whatsapp_number=whatsapp_number)

    try:
        payload = exchange_code(code)
    except SlackOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    authed_user = payload.get("authed_user", {})
    user_token = authed_user.get("access_token")
    if not user_token:
        return JsonResponse({"error": "Slack não retornou um user token (xoxp-). Verifique user_scope solicitado."}, status=502)

    team = payload.get("team", {})
    team_id = team.get("id", "")
    slack_user_id = authed_user.get("id", "")

    integration, _ = Integration.objects.update_or_create(
        user=user, provider="slack", name="slack",
        defaults={
            "status": Integration.Status.CONNECTED,
            "auth_type": Integration.AuthType.OAUTH2,
            "scopes": authed_user.get("scope", "").split(","),
            # Permite resolver de volta a este User quando uma mensagem chega
            # pelo webhook de eventos do Slack (integrations/slack/views.py).
            "external_account_id": f"{team_id}:{slack_user_id}" if team_id and slack_user_id else "",
        },
    )
    token, _ = OAuthToken.objects.get_or_create(integration=integration)
    token.access_token = user_token
    # Slack user tokens não expiram por padrão (sem token rotation) —
    # nenhum refresh_token é emitido nesse caso.
    token.refresh_token = authed_user.get("refresh_token", "")
    token.save()

    # bot token (xoxb-) é por workspace, não por usuário — ver SlackWorkspace.
    # Só existe se o app foi instalado com escopos de bot (BOT_SCOPES); em
    # instalações antigas/sem esses escopos, seguimos sem canal bidirecional
    # em vez de falhar a conexão do usuário (que já é válida por si só).
    bot_token = payload.get("access_token")
    if bot_token and team_id:
        workspace, _ = SlackWorkspace.objects.update_or_create(
            team_id=team_id,
            defaults={"team_name": team.get("name", ""), "bot_user_id": payload.get("bot_user_id", "")},
        )
        workspace.bot_access_token = bot_token
        workspace.save()
    else:
        logger.warning("slack_oauth_no_bot_token_issued", extra={"tool": "slack", "operation": "oauth_callback"})

    return JsonResponse({"status": "connected", "provider": "slack", "team": team.get("name")})
