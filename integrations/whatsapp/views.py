"""
Webhook do WhatsApp Business Cloud API (§11).

    WhatsApp -> Webhook -> Message Receiver -> Message Normalizer -> Agent
    -> Response -> WhatsApp

Processamento síncrono nesta fase (o ack de 200 ao Meta acontece após o
AgentEngine responder). Mover para fila assíncrona é trabalho da Etapa 9
(Scheduler/EventEngine), não um requisito desta fundação.
"""
from __future__ import annotations

import base64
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
from integrations.whatsapp.client import WhatsAppAPIError
from integrations.whatsapp.normalizer import iter_inbound_messages

logger = logging.getLogger("integrations")

DEFAULT_IMAGE_PROMPT = (
    "O usuário enviou esta imagem sem legenda. Descreva o que você vê e responda de forma útil."
)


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
        engine = AgentEngine()
        reply = engine.handle_inbound_text(user, conversation, text, external_message_id=external_id)
        attachments = engine.pending_attachments
    elif message_type == "audio":
        reply, attachments = _handle_audio(user, conversation, message, external_id)
    elif message_type == "image":
        reply, attachments = _handle_image(user, conversation, message, external_id)
    else:
        logger.info("whatsapp_unsupported_message_type", extra={"tool": "whatsapp", "operation": message_type})
        return

    _send_reply(user, wa_id, reply, attachments)


def _handle_audio(user: User, conversation: Conversation, message: dict, external_id: str | None) -> tuple[str, list[dict]]:
    media_id = message.get("audio", {}).get("id")
    whatsapp_adapter = tool_registry.get("whatsapp")
    transcription_adapter = tool_registry.get("transcription")

    if whatsapp_adapter is None or transcription_adapter is None or not media_id:
        return _reply_without_agent(
            conversation, Message.ContentType.AUDIO, external_id,
            "Recebi seu áudio, mas a transcrição de voz não está disponível nesta instalação.",
        ), []
    if not transcription_adapter.health_check(user).success:
        return _reply_without_agent(
            conversation, Message.ContentType.AUDIO, external_id,
            "Recebi seu áudio, mas a transcrição de voz ainda não está configurada nesta instalação. Pode escrever em texto?",
        ), []

    try:
        audio_bytes, mime_type = whatsapp_adapter.download_media(media_id)
    except WhatsAppAPIError:
        logger.exception("whatsapp_audio_download_failed")
        return _reply_without_agent(
            conversation, Message.ContentType.AUDIO, external_id,
            "Não consegui baixar o áudio enviado. Pode tentar reenviar?",
        ), []

    transcribe_result = transcription_adapter.execute(
        user, "transcribe", {"audio_bytes": audio_bytes, "mime_type": mime_type}
    )
    if not transcribe_result.success:
        logger.error(
            "whatsapp_audio_transcription_failed",
            extra={
                "tool": "transcription",
                "operation": "transcribe",
                "status": transcribe_result.error.code.value if transcribe_result.error else "UNKNOWN_ERROR",
            },
        )
        return _reply_without_agent(
            conversation, Message.ContentType.AUDIO, external_id,
            "Recebi seu áudio, mas não consegui transcrevê-lo agora. Pode tentar novamente ou escrever em texto?",
        ), []

    transcription = transcribe_result.data["text"]
    engine = AgentEngine()
    reply = engine.handle_inbound_audio(user, conversation, transcription, external_message_id=external_id)
    return reply, engine.pending_attachments


def _handle_image(user: User, conversation: Conversation, message: dict, external_id: str | None) -> tuple[str, list[dict]]:
    image_info = message.get("image", {})
    media_id = image_info.get("id")
    caption = image_info.get("caption", "")
    whatsapp_adapter = tool_registry.get("whatsapp")

    if whatsapp_adapter is None or not media_id:
        return _reply_without_agent(
            conversation, Message.ContentType.IMAGE, external_id,
            "Recebi sua imagem, mas não consegui processá-la agora.",
        ), []

    try:
        image_bytes, mime_type = whatsapp_adapter.download_media(media_id)
    except WhatsAppAPIError:
        logger.exception("whatsapp_image_download_failed")
        return _reply_without_agent(
            conversation, Message.ContentType.IMAGE, external_id,
            "Não consegui baixar a imagem enviada. Pode tentar reenviar?",
        ), []

    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    content_blocks = [
        {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_b64}},
        {"type": "text", "text": caption or DEFAULT_IMAGE_PROMPT},
    ]
    engine = AgentEngine()
    reply = engine.handle_inbound_image(
        user, conversation, content_blocks, caption=caption, external_message_id=external_id
    )
    return reply, engine.pending_attachments


def _reply_without_agent(conversation: Conversation, content_type: str, external_id: str | None, reply: str) -> str:
    """Persiste a mensagem recebida e a resposta sem passar pelo AgentEngine
    — usado quando não é possível nem tentar entender o conteúdo (mídia não
    configurada ou falha ao baixar/transcrever). Nunca finge compreensão."""
    Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.INBOUND,
        content_type=content_type,
        raw_text="",
        external_message_id=external_id,
    )
    Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.OUTBOUND,
        content_type=Message.ContentType.TEXT,
        raw_text=reply,
    )
    return reply


def _send_reply(user: User, wa_id: str, reply: str, attachments: list[dict] | None = None) -> None:
    whatsapp_adapter = tool_registry.get("whatsapp")
    if whatsapp_adapter is None:
        logger.error("whatsapp_adapter_not_registered")
        return

    attachments = attachments or []
    if attachments:
        for index, attachment in enumerate(attachments):
            # A legenda do texto de resposta do agente vai só na primeira
            # imagem — evita repetir o mesmo texto em cada mensagem quando
            # mais de uma imagem é gerada no mesmo turno.
            caption = reply if index == 0 else ""
            send_result = whatsapp_adapter.execute(
                user,
                "send_image",
                {
                    "to": wa_id,
                    "image_bytes": attachment["bytes"],
                    "mime_type": attachment.get("mime_type", "image/png"),
                    "caption": caption,
                },
            )
            if not send_result.success:
                logger.error(
                    "whatsapp_send_image_failed",
                    extra={
                        "tool": "whatsapp",
                        "operation": "send_image",
                        "status": send_result.error.code.value if send_result.error else "UNKNOWN_ERROR",
                    },
                )
        return

    if not reply:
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
