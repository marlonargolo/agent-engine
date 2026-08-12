"""URLs raiz (§17 Fase 2)."""
from django.contrib import admin
from django.urls import include, path

from agent.views import agent_message

urlpatterns = [
    path("admin/", admin.site.urls),

    path("api/webhooks/whatsapp/", include("integrations.whatsapp.urls")),

    path("api/oauth/google/", include("integrations.google_oauth.urls")),
    path("api/oauth/slack/", include("integrations.slack_oauth.urls")),

    path("api/integrations/", include("integrations.api_urls")),

    path("api/agent/message/", agent_message, name="agent-message"),
]
