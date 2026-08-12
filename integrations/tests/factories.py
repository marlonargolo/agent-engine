"""Helpers de teste para criar User + Integration + OAuthToken conectados."""
import datetime as dt

from core.models import Integration, User
from integrations.models import OAuthToken


def make_connected_user(provider: str, name: str, access_token: str = "fake-access-token", refresh_token: str = "fake-refresh-token"):
    user = User.objects.create(whatsapp_number="5571999990000", display_name="Teste")
    integration = Integration.objects.create(
        user=user, provider=provider, name=name,
        status=Integration.Status.CONNECTED, auth_type=Integration.AuthType.OAUTH2,
    )
    token = OAuthToken(integration=integration)
    token.access_token = access_token
    token.refresh_token = refresh_token
    token.expires_at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    token.save()
    return user
