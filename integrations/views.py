"""Endpoints de status de integrações — §24, §17 Fase 2."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from core.models import Integration, User
from core.tool_registry import registry


@api_view(["GET"])
def integrations_list(request):
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return Response({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)
    user = User.objects.filter(whatsapp_number=whatsapp_number).first()
    if not user:
        return Response({"integrations": []})
    integrations = Integration.objects.filter(user=user).values("provider", "name", "status", "scopes")
    return Response({"integrations": list(integrations)})


@api_view(["GET"])
def integrations_status(request):
    """Health check real de cada integração registrada, para o usuário informado."""
    whatsapp_number = request.GET.get("whatsapp_number")
    if not whatsapp_number:
        return Response({"error": "parâmetro 'whatsapp_number' é obrigatório"}, status=400)
    user = User.objects.filter(whatsapp_number=whatsapp_number).first()
    if not user:
        return Response({"error": "usuário não encontrado"}, status=404)
    return Response(registry.health_check_all(user))
