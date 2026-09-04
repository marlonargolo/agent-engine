from django.urls import path

from .views import google_oauth_callback, google_oauth_start

urlpatterns = [
    path("start", google_oauth_start, name="google-oauth-start"),
    path("callback/", google_oauth_callback, name="google-oauth-callback"),
]
