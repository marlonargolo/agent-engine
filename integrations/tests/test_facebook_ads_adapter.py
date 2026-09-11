"""Testes do FacebookAdsAdapter (§7, §31) — sem chamadas de rede reais.

Cobre a resolução de credenciais multi-tenant: cada usuário pode ter
conectado a própria conta via Login do Facebook (OAuth), via
compartilhamento com o Business Manager (token de sistema + ad_account_id
registrado), ou nenhuma das duas (cai no fallback global/.env, só para
instalações single-tenant/testes).
"""
import datetime as dt

import pytest

from core.models import Integration, User
from integrations.base import ErrorCode
from integrations.facebook_ads.adapter import FacebookAdsAdapter
from integrations.facebook_ads.client import FacebookAdsAPIError
from integrations.models import OAuthToken


class _FakeClient:
    def __init__(self, response=None, error: FacebookAdsAPIError | None = None):
        self._response = response
        self._error = error
        self.calls: list[tuple[str, dict]] = []

    def _record(self, name: str, **kwargs):
        self.calls.append((name, kwargs))
        if self._error:
            raise self._error
        return self._response

    def get_ad_account(self, fields=None):
        return self._record("get_ad_account", fields=fields)

    def list_campaigns(self, status_filter=None, **kwargs):
        return self._record("list_campaigns", status_filter=status_filter)

    def get_campaign(self, campaign_id, **kwargs):
        return self._record("get_campaign", campaign_id=campaign_id)

    def get_insights(self, object_id=None, date_preset=None, time_range=None, **kwargs):
        return self._record("get_insights", object_id=object_id, date_preset=date_preset, time_range=time_range)

    def list_ad_accounts(self, **kwargs):
        return self._record("list_ad_accounts")


@pytest.fixture
def user(db):
    return User.objects.create(whatsapp_number="5511999999999", display_name="Cliente")


def _connect_via_business_manager(user, ad_account_id="act_123"):
    return Integration.objects.create(
        user=user, provider="meta", name="facebook_ads",
        status=Integration.Status.CONNECTED, auth_type=Integration.AuthType.API_KEY,
        external_account_id=ad_account_id,
    )


def _connect_via_oauth(user, ad_account_id="act_777", access_token="oauth-token-abc"):
    integration = Integration.objects.create(
        user=user, provider="meta", name="facebook_ads",
        status=Integration.Status.CONNECTED, auth_type=Integration.AuthType.OAUTH2,
        external_account_id=ad_account_id,
    )
    token = OAuthToken(integration=integration)
    token.access_token = access_token
    token.refresh_token = ""
    token.expires_at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    token.save()
    return integration


def _configured_settings(settings):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = "system-token"
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = "act_global"


def test_health_check_not_configured_when_no_credentials_anywhere(settings, user):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = ""
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = ""
    adapter = FacebookAdsAdapter()
    result = adapter.health_check(user)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_execute_fails_honestly_when_no_credentials_anywhere(settings, user):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = ""
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = ""
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user, operation="list_campaigns", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_falls_back_to_global_config_when_user_has_nothing_connected(settings, user):
    """Instalação single-tenant/teste: sem Integration nenhuma para o
    usuário, usa FACEBOOK_ADS_ACCESS_TOKEN + FACEBOOK_ADS_AD_ACCOUNT_ID."""
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"id": "1", "name": "Campanha A"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user, operation="list_campaigns", parameters={})

    assert result.success is True
    assert result.data == [{"id": "1", "name": "Campanha A"}]


def test_business_manager_path_uses_system_token_with_users_own_account(settings, user):
    """Opção 1 (recomendada): usuário compartilhou a conta via Business
    Manager e registrou o ad_account_id (set_ad_account) — usa o token de
    sistema desta instalação, mas aponta para a conta DELE."""
    _configured_settings(settings)
    _connect_via_business_manager(user, ad_account_id="act_cliente_1")
    adapter = FacebookAdsAdapter()

    credentials = adapter._resolve_credentials(user)

    assert credentials == ("system-token", "act_cliente_1")


def test_oauth_path_uses_users_own_token(settings, user):
    """Opção 2: usuário conectou via Login do Facebook — usa o token OAuth
    dele, não o token de sistema da instalação."""
    _configured_settings(settings)
    _connect_via_oauth(user, ad_account_id="act_cliente_2", access_token="oauth-token-abc")
    adapter = FacebookAdsAdapter()

    credentials = adapter._resolve_credentials(user)

    assert credentials == ("oauth-token-abc", "act_cliente_2")


def test_oauth_expired_token_fails_honestly_instead_of_falling_back(settings, user):
    """Se o usuário conectou via OAuth mas o token expirou, o agente nunca
    deve silenciosamente usar o token de sistema no lugar dele — a Meta não
    emite refresh_token, então a única opção honesta é pedir reconexão."""
    _configured_settings(settings)
    integration = _connect_via_oauth(user, ad_account_id="act_cliente_2")
    integration.oauth_token.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    integration.oauth_token.save()
    adapter = FacebookAdsAdapter()

    assert adapter._resolve_credentials(user) is None


def test_two_users_have_independent_ad_accounts(settings, db):
    _configured_settings(settings)
    user_a = User.objects.create(whatsapp_number="5511111111111", display_name="Cliente A")
    user_b = User.objects.create(whatsapp_number="5511222222222", display_name="Cliente B")
    _connect_via_business_manager(user_a, ad_account_id="act_a")
    _connect_via_business_manager(user_b, ad_account_id="act_b")
    adapter = FacebookAdsAdapter()

    assert adapter._resolve_credentials(user_a) == ("system-token", "act_a")
    assert adapter._resolve_credentials(user_b) == ("system-token", "act_b")


def test_set_ad_account_creates_integration(user):
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user, operation="set_ad_account", parameters={"ad_account_id": "act_999"})

    assert result.success is True
    integration = Integration.objects.get(user=user, provider="meta", name="facebook_ads")
    assert integration.external_account_id == "act_999"
    assert integration.status == Integration.Status.CONNECTED
    assert integration.auth_type == Integration.AuthType.API_KEY


def test_set_ad_account_does_not_downgrade_oauth_auth_type(user):
    _connect_via_oauth(user, ad_account_id="act_old")
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user, operation="set_ad_account", parameters={"ad_account_id": "act_new"})

    assert result.success is True
    integration = Integration.objects.get(user=user, provider="meta", name="facebook_ads")
    assert integration.external_account_id == "act_new"
    assert integration.auth_type == Integration.AuthType.OAUTH2  # preservado


def test_set_ad_account_missing_id_never_fakes_success(user):
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user, operation="set_ad_account", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_set_ad_account_without_user_never_fakes_success():
    adapter = FacebookAdsAdapter()

    result = adapter.execute(None, operation="set_ad_account", parameters={"ad_account_id": "act_1"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_set_ad_account_rejects_account_already_claimed_by_another_user(db):
    user_a = User.objects.create(whatsapp_number="5511111111111", display_name="Cliente A")
    user_b = User.objects.create(whatsapp_number="5511222222222", display_name="Cliente B")
    _connect_via_business_manager(user_a, ad_account_id="act_shared")
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user_b, operation="set_ad_account", parameters={"ad_account_id": "act_shared"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_list_ad_accounts_prefers_oauth_token_over_system_token(settings, user):
    _configured_settings(settings)
    _connect_via_oauth(user, ad_account_id="act_cliente", access_token="oauth-token-xyz")
    adapter = FacebookAdsAdapter()

    assert adapter._resolve_access_token(user) == "oauth-token-xyz"


def test_list_ad_accounts_falls_back_to_system_token_without_oauth(settings, user):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter()

    assert adapter._resolve_access_token(user) == "system-token"


def test_list_ad_accounts_success(settings, user):
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"id": "act_123", "name": "Minha Conta"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user, operation="list_ad_accounts", parameters={})

    assert result.success is True
    assert result.data == [{"id": "act_123", "name": "Minha Conta"}]


def test_get_campaign_missing_id_never_fakes_success(settings, user):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user, operation="get_campaign", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_get_campaign_success(settings, user):
    _configured_settings(settings)
    client = _FakeClient(response={"id": "999", "name": "Campanha B", "status": "PAUSED"})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user, operation="get_campaign", parameters={"campaign_id": "999"})

    assert result.success is True
    assert result.data["id"] == "999"


def test_get_insights_defaults_to_account_level(settings, user):
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"campaign_id": "1", "spend": "10.5", "impressions": "100"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user, operation="get_insights", parameters={})

    assert result.success is True
    assert result.metadata["count"] == 1


def test_get_insights_requires_since_and_until_together(settings, user):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user, operation="get_insights", parameters={"since": "2026-01-01"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_api_error_maps_auth_error_for_expired_token(settings, user):
    _configured_settings(settings)
    error = FacebookAdsAPIError(401, {"error": {"message": "Token expirado", "code": 190}})
    adapter = FacebookAdsAdapter(client=_FakeClient(error=error))

    result = adapter.execute(user, operation="list_campaigns", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.AUTH_ERROR


def test_api_error_maps_rate_limit(settings, user):
    _configured_settings(settings)
    error = FacebookAdsAPIError(429, {"error": {"message": "Too many calls"}})
    adapter = FacebookAdsAdapter(client=_FakeClient(error=error))

    result = adapter.execute(user, operation="get_insights", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.RATE_LIMIT


def test_execute_unsupported_operation(settings, user):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user, operation="delete_campaign", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_disconnect_removes_integration(settings, user):
    _configured_settings(settings)
    _connect_via_business_manager(user)
    adapter = FacebookAdsAdapter()

    result = adapter.disconnect(user)

    assert result.success is True
    assert result.data == {"disconnected": True}
    assert not Integration.objects.filter(user=user, provider="meta", name="facebook_ads").exists()
