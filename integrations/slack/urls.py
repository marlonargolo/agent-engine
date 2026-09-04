from django.urls import path

from integrations.slack import views

urlpatterns = [
    path("events", views.events, name="slack-events-webhook"),
]
