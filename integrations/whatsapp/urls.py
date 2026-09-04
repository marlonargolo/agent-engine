from django.urls import path

from integrations.whatsapp import views

urlpatterns = [
    path("", views.webhook, name="whatsapp-webhook"),
]
