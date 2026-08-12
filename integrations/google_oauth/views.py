"""Endpoints OAuth reais do Google — §9, §17 Fase 2."""
from __future__ import annotations

import secrets

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from core.models import Integration, User
from integrations.google_oauth.client import (
    GoogleOAuthError,
    build_authorization_url,
    exchange_code,
    token_expiry_from_expires_in,
)
from integrations.models import OAuthToken

# Estado simples em memória de processo -> em produção real, usar cache
# (Redis) com TTL. Documentado como limitação em SECURITY.md.
_pending_states: dict[str, str] = {}


@require_http_methods(["GET"])
def google_oauth_start(request: HttpRequest) -> HttpResponse:
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return JsonResponse({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)

    state = secrets.token_urlsafe(24)
    _pending_states[state] = whatsapp_number

    try:
        url = build_authorization_url(state)
    except GoogleOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=500)
    return HttpResponse(f'<a href="{url}">Conectar Google</a>', content_type="text/html")


@require_http_methods(["GET"])
def google_oauth_callback(request: HttpRequest) -> JsonResponse:
    code = request.GET.get("code")
    state = request.GET.get("state")
    error = request.GET.get("error")

    if error:
        return JsonResponse({"error": f"Google retornou erro: {error}"}, status=400)
    if not code or not state or state not in _pending_states:
        return JsonResponse({"error": "state inválido ou ausente"}, status=400)

    whatsapp_number = _pending_states.pop(state)
    user, _ = User.objects.get_or_create(whatsapp_number=whatsapp_number)

    try:
        payload = exchange_code(code)
    except GoogleOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    granted_scopes = payload.get("scope", "").split()
    access_token = payload["access_token"]
    refresh_token = payload.get("refresh_token", "")
    expires_in = payload.get("expires_in")
    expires_at = token_expiry_from_expires_in(expires_in) if expires_in else None

    # Uma única credencial do Google cobre Calendar + Gmail nesta fase
    # (mesmo authorization code, mesmos scopes concedidos); cada Integration
    # aponta para o MESMO token, mas cada adapter valida seus próprios scopes
    # antes de operar.
    for tool_name in ("calendar", "gmail"):
        integration, _ = Integration.objects.update_or_create(
            user=user, provider="google", name=tool_name,
            defaults={
                "status": Integration.Status.CONNECTED,
                "auth_type": Integration.AuthType.OAUTH2,
                "scopes": granted_scopes,
            },
        )
        token, _ = OAuthToken.objects.get_or_create(integration=integration)
        token.access_token = access_token
        token.refresh_token = refresh_token
        token.expires_at = expires_at
        token.scopes = granted_scopes
        token.save()

    return JsonResponse({"status": "connected", "provider": "google", "scopes": granted_scopes})
