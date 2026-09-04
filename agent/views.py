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

    reply = AgentEngine().handle_inbound_text(user, conversation, text)
    return Response({"reply": reply})
