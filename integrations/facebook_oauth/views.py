"""Endpoints do Login do Facebook (OAuth) — alternativa ao compartilhamento
via Business Manager para o cliente conectar a própria conta de anúncios."""
from __future__ import annotations

import logging
import secrets

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from core.models import Integration, User
from integrations.facebook_oauth.client import (
    FacebookOAuthError,
    build_authorization_url,
    exchange_code,
    exchange_for_long_lived_token,
    token_expiry_from_expires_in,
)
from integrations.models import OAuthToken

logger = logging.getLogger("integrations")

STATE_TTL = 600
STATE_CACHE_PREFIX = "facebook_oauth_state"


@require_http_methods(["GET"])
def facebook_oauth_start(request: HttpRequest) -> HttpResponse:
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return JsonResponse({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)

    state = secrets.token_urlsafe(24)
    cache.set(f"{STATE_CACHE_PREFIX}:{state}", whatsapp_number, timeout=STATE_TTL)

    try:
        url = build_authorization_url(state)
    except FacebookOAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=500)
    return HttpResponse(f'<a href="{url}">Conectar minha conta de anúncios do Facebook</a>', content_type="text/html")


@require_http_methods(["GET"])
def facebook_oauth_callback(request: HttpRequest) -> JsonResponse:
    code = request.GET.get("code")
    state = request.GET.get("state")
    error = request.GET.get("error")

    if error:
        return JsonResponse({"error": f"Facebook retornou erro: {error}"}, status=400)

    whatsapp_number = cache.get(f"{STATE_CACHE_PREFIX}:{state}") if state else None
    if not whatsapp_number:
        return JsonResponse({"error": "state inválido ou ausente"}, status=400)

    cache.delete(f"{STATE_CACHE_PREFIX}:{state}")
    user, _ = User.objects.get_or_create(whatsapp_number=whatsapp_number)

    try:
        short_lived = exchange_code(code)
        long_lived = exchange_for_long_lived_token(short_lived["access_token"])
    except FacebookOAuthError as exc:
        logger.error("facebook_oauth_exchange_failed", extra={"tool": "facebook_oauth", "operation": "callback"})
        return JsonResponse({"error": str(exc)}, status=502)

    access_token = long_lived["access_token"]
    expires_at = token_expiry_from_expires_in(long_lived.get("expires_in"))
    scopes = ["ads_read"]

    integration, _ = Integration.objects.update_or_create(
        user=user, provider="meta", name="facebook_ads",
        defaults={
            "status": Integration.Status.CONNECTED,
            "auth_type": Integration.AuthType.OAUTH2,
            "scopes": scopes,
        },
    )
    token, _ = OAuthToken.objects.get_or_create(integration=integration)
    token.access_token = access_token
    # A Meta não emite refresh_token para tokens de usuário — ver token_service.py.
    token.refresh_token = ""
    token.expires_at = expires_at
    token.scopes = scopes
    token.save()

    return JsonResponse({
        "status": "connected",
        "provider": "meta",
        "scopes": scopes,
        "next_step": (
            "Envie uma mensagem no WhatsApp pedindo para listar suas contas de anúncios "
            "e escolher qual conectar."
        ),
    })
