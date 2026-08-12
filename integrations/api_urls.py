from django.urls import path

from .views import integrations_list, integrations_status

urlpatterns = [
    path("", integrations_list, name="integrations-list"),
    path("status/", integrations_status, name="integrations-status"),
]
