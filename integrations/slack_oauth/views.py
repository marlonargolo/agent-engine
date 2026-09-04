"""Endpoints OAuth reais do Slack — §9, §15 Fase 2."""
from __future__ import annotations

import secrets

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from core.models import Integration, User
from integrations.models import OAuthToken
from integrations.slack_oauth.client import SlackOAuthError, build_authorization_url, exchange_code

_pending_states: dict[str, str] = {}


@require_http_methods(["GET"])
def slack_oauth_start(request: HttpRequest) -> HttpResponse:
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return JsonResponse({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)

    state = secrets.token_urlsafe(24)
    _pending_states[state] = whatsapp_number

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
    if not code or not state or state not in _pending_states:
        return JsonResponse({"error": "state inválido ou ausente"}, status=400)

    whatsapp_number = _pending_states.pop(state)
    user, _ = User.objects.get_or_create(whatsapp_number=whatsapp_number)

    try:
        payload = exchange_code(code)
    except SlackOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    authed_user = payload.get("authed_user", {})
    user_token = authed_user.get("access_token")
    if not user_token:
        return JsonResponse({"error": "Slack não retornou um user token (xoxp-). Verifique user_scope solicitado."}, status=502)

    integration, _ = Integration.objects.update_or_create(
        user=user, provider="slack", name="slack",
        defaults={
            "status": Integration.Status.CONNECTED,
            "auth_type": Integration.AuthType.OAUTH2,
            "scopes": authed_user.get("scope", "").split(","),
        },
    )
    token, _ = OAuthToken.objects.get_or_create(integration=integration)
    token.access_token = user_token
    # Slack user tokens não expiram por padrão (sem token rotation) —
    # nenhum refresh_token é emitido nesse caso.
    token.refresh_token = authed_user.get("refresh_token", "")
    token.save()

    return JsonResponse({"status": "connected", "provider": "slack", "team": payload.get("team", {}).get("name")})
