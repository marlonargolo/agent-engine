"""Endpoint POST /api/agent/message/ — permite testar o Agent Engine
diretamente via API, sem depender do WhatsApp (§17 Fase 2)."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from agent.engine import AgentEngine
from core.models import Conversation, User


@api_view(["POST"])
def agent_message(request):
    whatsapp_number = request.data.get("whatsapp_number")
    text = request.data.get("message")

    if not whatsapp_number or not text:
        return Response({"error": "'whatsapp_number' e 'message' são obrigatórios."}, status=400)

    user, _ = User.objects.get_or_create(whatsapp_number=whatsapp_number, defaults={"display_name": whatsapp_number})
    conversation, _ = Conversation.objects.get_or_create(user=user, channel="api", is_active=True)

    engine = AgentEngine()
    try:
        result = engine.handle_message(user=user, conversation=conversation, text=text)
    except RuntimeError as exc:
        # Falha de configuração do provedor de IA (ex.: API key ausente) —
        # nunca inventamos uma resposta, retornamos o erro real (§3, §32).
        return Response({"error": str(exc)}, status=503)

    return Response({"reply": result.reply_text})
