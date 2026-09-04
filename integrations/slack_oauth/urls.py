from django.urls import path

from .views import slack_oauth_callback, slack_oauth_start

urlpatterns = [
    path("start", slack_oauth_start, name="slack-oauth-start"),
    path("callback", slack_oauth_callback, name="slack-oauth-callback"),
]
