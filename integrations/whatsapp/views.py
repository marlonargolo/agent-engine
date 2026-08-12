"""
Webhook REAL da WhatsApp Business Cloud API — §4, §10, §29 Fase 2.

GET  -> verificação do webhook pela Meta (hub.challenge)
POST -> recebimento de mensagens reais, validação de assinatura,
        persistência, despacho ao Agent Engine e envio da resposta.

Documentação oficial usada:
  https://developers.facebook.com/docs/graph-api/webhooks/getting-started
  https://developers.facebook.com/docs/whatsapp/cloud-api/guides/set-up-webhooks
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from agent.engine import AgentEngine
from audit.services import audit_log
from core.models import Conversation, Message, User
from integrations.whatsapp.client import WhatsAppError, send_text_message

logger = logging.getLogger("integrations")


def _verify_signature(request: HttpRequest) -> bool:
    """Valida X-Hub-Signature-256 conforme documentação oficial da Meta (§29)."""
    app_secret = settings.WHATSAPP_APP_SECRET
    if not app_secret:
        # Sem app secret configurado, não há como validar — falha explícita
        # e visível em log, nunca aceita silenciosamente.
        logger.error("whatsapp_webhook_no_app_secret_configured")
        return False

    signature_header = request.headers.get("X-Hub-Signature-256", "")
    if not signature_header.startswith("sha256="):
        return False
    expected_signature = signature_header.split("sha256=", 1)[1]

    computed = hmac.new(app_secret.encode(), request.body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, expected_signature)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def whatsapp_webhook(request: HttpRequest):
    if request.method == "GET":
        return _handle_verification(request)
    return _handle_incoming(request)


def _handle_verification(request: HttpRequest) -> HttpResponse:
    mode = request.GET.get("hub.mode")
    token = request.GET.get("hub.verify_token")
    challenge = request.GET.get("hub.challenge")

    if mode == "subscribe" and token == settings.WHATSAPP_VERIFY_TOKEN:
        return HttpResponse(challenge, content_type="text/plain")
    logger.warning("whatsapp_webhook_verification_failed")
    return HttpResponse(status=403)


def _handle_incoming(request: HttpRequest) -> JsonResponse:
    if not _verify_signature(request):
        logger.warning("whatsapp_webhook_invalid_signature")
        return JsonResponse({"error": "invalid signature"}, status=403)

    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid json"}, status=400)

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for raw_message in value.get("messages", []):
                _process_message(raw_message)

    # A Meta exige HTTP 200 rápido para não reenviar o mesmo evento.
    return JsonResponse({"status": "received"})


def _process_message(raw_message: dict) -> None:
    from_number = raw_message.get("from")
    message_type = raw_message.get("type")
    external_id = raw_message.get("id")

    if message_type == "text":
        text = raw_message.get("text", {}).get("body", "")
        content_type = Message.ContentType.TEXT
    elif message_type == "audio":
        # Download + transcrição real ainda não implementados nesta etapa
        # (§11 — arquitetura preparada, funcionalidade não declarada como pronta).
        text = None
        content_type = Message.ContentType.AUDIO
    else:
        logger.info("whatsapp_unsupported_message_type", extra={"status": message_type})
        return

    user, _ = User.objects.get_or_create(
        whatsapp_number=from_number, defaults={"display_name": from_number}
    )
    conversation, _ = Conversation.objects.get_or_create(user=user, channel="whatsapp", is_active=True)

    message = Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.INBOUND,
        content_type=content_type,
        raw_text=text or "",
        external_message_id=external_id,
    )

    if content_type == Message.ContentType.AUDIO:
        _reply(user, from_number, conversation,
               "Recebi seu áudio, mas a transcrição de áudio ainda não está disponível nesta versão. "
               "Pode me mandar por texto?")
        return

    audit_log(
        user=user, intent="whatsapp.message_received", tool="whatsapp", operation="webhook",
        status="success", parameters_safe={"message_id": str(message.id)},
    )

    engine = AgentEngine()
    try:
        result = engine.handle_message(user=user, conversation=conversation, text=text)
    except RuntimeError as exc:
        logger.error("agent_engine_config_error", extra={"status": "failed"})
        _reply(user, from_number, conversation,
               "Não consegui processar sua mensagem agora porque um serviço de IA não está configurado. "
               "Avise o administrador do sistema.")
        audit_log(
            user=user, intent="agent.config_error", tool="agent", operation="handle_message",
            status="failed", error_code="INTEGRATION_UNAVAILABLE", parameters_safe={"error": str(exc)},
        )
        return

    _reply(user, from_number, conversation, result.reply_text)


def _reply(user, to_number: str, conversation: Conversation, text: str) -> None:
    Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.OUTBOUND,
        content_type=Message.ContentType.TEXT,
        raw_text=text,
    )
    try:
        send_text_message(to=to_number, body=text)
        audit_log(
            user=user, intent="whatsapp.message_sent", tool="whatsapp", operation="send",
            status="success", parameters_safe={"to": to_number},
        )
    except WhatsAppError as exc:
        logger.error("whatsapp_send_error", extra={"status": "failed"})
        audit_log(
            user=user, intent="whatsapp.message_sent", tool="whatsapp", operation="send",
            status="failed", parameters_safe={"to": to_number}, error_code="EXTERNAL_SERVICE_ERROR",
        )
