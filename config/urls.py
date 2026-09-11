"""
URLs raiz.

Todo o namespace público vive sob `/api/` (ver API.md). Cada integração
concentra suas próprias rotas em `<app>/urls.py`; este arquivo só faz a
montagem — nenhuma integração nova deve exigir tocar em outro lugar além
de adicionar sua linha aqui.
"""
from django.urls import include, path

urlpatterns: list = [
    path(
        "api/",
        include(
            [
                path("webhooks/whatsapp/", include("integrations.whatsapp.urls")),
                path("webhooks/slack/", include("integrations.slack.urls")),
                path("oauth/google/", include("integrations.google_oauth.urls")),
                path("oauth/slack/", include("integrations.slack_oauth.urls")),
                path("oauth/facebook/", include("integrations.facebook_oauth.urls")),
                path("integrations/", include("integrations.api_urls")),
                path("agent/", include("agent.urls")),
            ]
        ),
    ),
]
