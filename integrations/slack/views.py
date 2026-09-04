"""
Webhook de eventos do Slack (Events API) — canal bidirecional (§9, §16 Fase 2).

    Slack -> Webhook (event_callback) -> AgentEngine -> Resposta -> Slack

Espelha o padrão do webhook do WhatsApp (integrations/whatsapp/views.py): o
mesmo AgentEngine, com o mesmo User/Conversation/memória, apenas o canal
muda. Isso é o que permite à mesma pessoa continuar a mesma conversa com o
agente tanto pelo WhatsApp quanto pelo Slack.

Deliberadamente restrito a dois tipos de evento:
  - "message" em uma DM (channel_type "im") com o bot;
  - "app_mention" (o usuário mencionou o bot em um canal).
Nunca respondemos a mensagens de canal que não mencionem o bot — isso exigiria
o escopo largo "message.channels" e faria o agente falar em conversas alheias.

Processamento síncrono nesta fase, como o webhook do WhatsApp (mover para
fila assíncrona é trabalho do Scheduler/EventEngine, não desta fundação).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time

import requests
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from agent.engine import AgentEngine
from core.models import Conversation, Integration
from integrations.models import SlackWorkspace

logger = logging.getLogger("integrations")

SLACK_API_BASE = "https://slack.com/api"
MAX_TIMESTAMP_SKEW_SECONDS = 60 * 5


@csrf_exempt
def events(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    return _receive(request)


def _valid_signature(request) -> bool:
    secret = settings.SLACK_SIGNING_SECRET
    if not secret:
        # Sem Signing Secret configurado não há como validar a assinatura.
        # Aceitamos mesmo assim (dev/test), mas isso é inseguro em produção
        # (§37) — configure SLACK_SIGNING_SECRET antes de expor publicamente.
        logger.warning("slack_webhook_signature_check_disabled")
        return True

    timestamp = request.headers.get("X-Slack-Request-Timestamp", "")
    signature_header = request.headers.get("X-Slack-Signature", "")
    if not timestamp or not signature_header:
        return False
    try:
        if abs(time.time() - float(timestamp)) > MAX_TIMESTAMP_SKEW_SECONDS:
            return False
    except ValueError:
        return False

    base = f"v0:{timestamp}:{request.body.decode('utf-8')}".encode("utf-8")
    expected = "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _receive(request) -> HttpResponse:
    if not _valid_signature(request):
        return HttpResponseForbidden("Assinatura inválida.")

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "payload inválido"}, status=400)

    if payload.get("type") == "url_verification":
        return JsonResponse({"challenge": payload.get("challenge", "")})

    # O Slack reenvia o mesmo evento em caso de timeout/erro no ack. Nunca
    # reprocessamos um retry — apenas confirmamos recebimento — para não
    # mandar a mesma resposta duas vezes para o usuário.
    if request.headers.get("X-Slack-Retry-Num"):
        return JsonResponse({"status": "ok"})

    if payload.get("type") == "event_callback":
        try:
            _handle_event(payload.get("team_id", ""), payload.get("event", {}))
        except Exception:  # noqa: BLE001 — nunca deixar uma mensagem quebrar o ack ao Slack
            logger.exception("slack_event_handling_failed")

    return JsonResponse({"status": "ok"})


def _handle_event(team_id: str, event: dict) -> None:
    event_type = event.get("type")
    if event_type not in ("message", "app_mention"):
        return
    # Ignora eco do próprio bot, edições/remoções e outras subtypes de sistema
    # — sem isso o bot acabaria respondendo à própria resposta (loop).
    if event.get("bot_id") or event.get("subtype"):
        return
    if event_type == "message" and event.get("channel_type") != "im":
        return

    slack_user_id = event.get("user")
    text = event.get("text", "")
    channel_id = event.get("channel")
    external_id = event.get("client_msg_id") or event.get("ts")

    if not slack_user_id or not text or not channel_id or not team_id:
        return

    integration = _resolve_integration(team_id, slack_user_id)
    if integration is None:
        _reply_unlinked_account(team_id, channel_id)
        return

    user = integration.user
    conversation, _ = Conversation.objects.get_or_create(user=user, channel="slack", is_active=True)
    reply = AgentEngine().handle_inbound_text(user, conversation, text, external_message_id=external_id)
    _send_reply(team_id, channel_id, reply)


def _resolve_integration(team_id: str, slack_user_id: str) -> Integration | None:
    return (
        Integration.objects.filter(
            provider="slack", name="slack", external_account_id=f"{team_id}:{slack_user_id}"
        )
        .select_related("user")
        .first()
    )


def _get_bot_token(team_id: str) -> str | None:
    try:
        return SlackWorkspace.objects.get(team_id=team_id).bot_access_token
    except SlackWorkspace.DoesNotExist:
        return None


def _post_message(bot_token: str, channel_id: str, text: str) -> None:
    response = requests.post(
        f"{SLACK_API_BASE}/chat.postMessage",
        headers={"Authorization": f"Bearer {bot_token}"},
        json={"channel": channel_id, "text": text},
        timeout=15,
    )
    payload = response.json()
    if not payload.get("ok"):
        logger.error(
            "slack_bot_send_failed",
            extra={"tool": "slack", "operation": "send", "error": payload.get("error", "unknown_error")},
        )


def _send_reply(team_id: str, channel_id: str, text: str) -> None:
    bot_token = _get_bot_token(team_id)
    if not bot_token:
        logger.error("slack_reply_failed_no_bot_token", extra={"tool": "slack", "operation": "send"})
        return
    _post_message(bot_token, channel_id, text)


def _reply_unlinked_account(team_id: str, channel_id: str) -> None:
    # A pessoa que escreveu não tem (ou ainda não completou) sua própria
    # conexão OAuth do Slack — não há User/memória para rotear ao AgentEngine.
    # Isso não é uma falha silenciosa: avisamos honestamente e apontamos o
    # caminho real de conexão, em vez de inventar uma resposta genérica.
    bot_token = _get_bot_token(team_id)
    if not bot_token:
        logger.info("slack_event_from_unlinked_account_no_bot_token", extra={"tool": "slack", "operation": "event"})
        return
    message = (
        "Sua conta do Slack ainda não está conectada a um usuário deste agente. "
        "Peça para conectar via /oauth/slack/start?whatsapp_number=<seu número de WhatsApp>."
    )
    _post_message(bot_token, channel_id, message)
