"""
URLs raiz.

Nesta Etapa 1 ainda não há endpoints HTTP expostos (o webhook do WhatsApp
é a Etapa 3). Deixamos o roteador pronto para receber os próximos apps.
"""
from django.urls import include, path

urlpatterns: list = [
    path("webhooks/whatsapp/", include("integrations.whatsapp.urls")),
    path("oauth/google/", include("integrations.google_oauth.urls")),
]
