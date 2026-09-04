from django.urls import path

from .views import agent_message

urlpatterns = [
    path("message/", agent_message, name="agent-message"),
]
