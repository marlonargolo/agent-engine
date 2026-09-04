"""
Webhook do WhatsApp Business Cloud API (§11).

    WhatsApp -> Webhook -> Message Receiver -> Message Normalizer -> Agent
    -> Response -> WhatsApp

Processamento síncrono nesta fase (o ack de 200 ao Meta acontece após o
AgentEngine responder). Mover para fila assíncrona é trabalho da Etapa 9
(Scheduler/EventEngine), não um requisito desta fundação.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from agent.engine import AgentEngine
from core.models import Conversation, Message, User
from core.tool_registry import registry as tool_registry
from integrations.whatsapp.normalizer import iter_inbound_messages

logger = logging.getLogger("integrations")


@csrf_exempt
def webhook(request):
    if request.method == "GET":
        return _verify(request)
    if request.method == "POST":
        return _receive(request)
    return HttpResponseNotAllowed(["GET", "POST"])


def _verify(request) -> HttpResponse:
    mode = request.GET.get("hub.mode")
    token = request.GET.get("hub.verify_token")
    challenge = request.GET.get("hub.challenge", "")

    if mode == "subscribe" and token == settings.WHATSAPP_VERIFY_TOKEN:
        return HttpResponse(challenge)

    if not mode and not token:
        return HttpResponse("ok")

    return HttpResponseForbidden("Verificação de webhook inválida.")


def _valid_signature(request) -> bool:
    secret = settings.WHATSAPP_APP_SECRET
    if not secret:
        # Sem App Secret configurado não há como validar a assinatura.
        # Aceitamos mesmo assim (dev/test), mas isso é inseguro em produção
        # (§37) — configure WHATSAPP_APP_SECRET antes de expor publicamente.
        logger.warning("whatsapp_webhook_signature_check_disabled")
        return True
    signature_header = request.headers.get("X-Hub-Signature-256", "")
    if not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), request.body, hashlib.sha256).hexdigest()
    provided = signature_header.split("=", 1)[1]
    return hmac.compare_digest(expected, provided)


def _receive(request) -> HttpResponse:
    if not _valid_signature(request):
        return HttpResponseForbidden("Assinatura inválida.")

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "payload inválido"}, status=400)

    for wa_id, contact_name, message in iter_inbound_messages(payload):
        try:
            _handle_message(wa_id, contact_name, message)
        except Exception:  # noqa: BLE001 — nunca deixar uma mensagem quebrar o ack ao Meta
            logger.exception("whatsapp_message_handling_failed")

    return JsonResponse({"status": "ok"})


def _handle_message(wa_id: str, contact_name: str, message: dict) -> None:
    user, _created = User.objects.get_or_create(whatsapp_number=wa_id, defaults={"display_name": contact_name})
    if contact_name and not user.display_name:
        user.display_name = contact_name
        user.save(update_fields=["display_name", "updated_at"])

    conversation, _created = Conversation.objects.get_or_create(
        user=user, channel="whatsapp", is_active=True
    )

    message_type = message.get("type")
    external_id = message.get("id")

    if message_type == "text":
        text = message.get("text", {}).get("body", "")
        reply = AgentEngine().handle_inbound_text(user, conversation, text, external_message_id=external_id)
    elif message_type == "audio":
        reply = _handle_unsupported_audio(conversation, external_id)
    else:
        logger.info("whatsapp_unsupported_message_type", extra={"tool": "whatsapp", "operation": message_type})
        return

    _send_reply(user, wa_id, reply)


def _handle_unsupported_audio(conversation: Conversation, external_id: str | None) -> str:
    Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.INBOUND,
        content_type=Message.ContentType.AUDIO,
        raw_text="",
        external_message_id=external_id,
    )
    # §12: até a transcrição de áudio ser implementada, o agente nunca deve
    # fingir que entendeu o conteúdo — apenas informa a limitação.
    reply = (
        "Recebi seu áudio, mas a transcrição de mensagens de voz ainda não está "
        "disponível nesta fase. Pode repetir em texto?"
    )
    Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.OUTBOUND,
        content_type=Message.ContentType.TEXT,
        raw_text=reply,
    )
    return reply


def _send_reply(user: User, wa_id: str, reply: str) -> None:
    whatsapp_adapter = tool_registry.get("whatsapp")
    if whatsapp_adapter is None:
        logger.error("whatsapp_adapter_not_registered")
        return
    send_result = whatsapp_adapter.execute(user, "send", {"to": wa_id, "body": reply})
    if not send_result.success:
        logger.error(
            "whatsapp_send_failed",
            extra={
                "tool": "whatsapp",
                "operation": "send",
                "status": send_result.error.code.value if send_result.error else "UNKNOWN_ERROR",
            },
        )
