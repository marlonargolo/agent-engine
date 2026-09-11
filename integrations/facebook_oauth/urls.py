from django.urls import path

from .views import facebook_oauth_callback, facebook_oauth_start

urlpatterns = [
    path("start", facebook_oauth_start, name="facebook-oauth-start"),
    path("callback", facebook_oauth_callback, name="facebook-oauth-callback"),
]
