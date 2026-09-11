"""Testes do FacebookAdsAdapter (§7, §31) — sem chamadas de rede reais."""
from integrations.base import ErrorCode
from integrations.facebook_ads.adapter import FacebookAdsAdapter
from integrations.facebook_ads.client import FacebookAdsAPIError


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


def _configured_settings(settings):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = "token"
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = "123"


def test_health_check_not_configured_when_credentials_missing(settings):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = ""
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = ""
    adapter = FacebookAdsAdapter()
    result = adapter.health_check(user=None)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_execute_fails_honestly_when_not_configured(settings):
    settings.FACEBOOK_ADS_ACCESS_TOKEN = ""
    settings.FACEBOOK_ADS_AD_ACCOUNT_ID = ""
    adapter = FacebookAdsAdapter()

    result = adapter.execute(user=None, operation="list_campaigns", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_list_campaigns_success(settings):
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"id": "1", "name": "Campanha A", "status": "ACTIVE"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user=None, operation="list_campaigns", parameters={})

    assert result.success is True
    assert result.data == [{"id": "1", "name": "Campanha A", "status": "ACTIVE"}]
    assert result.metadata["count"] == 1


def test_get_campaign_missing_id_never_fakes_success(settings):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user=None, operation="get_campaign", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_get_campaign_success(settings):
    _configured_settings(settings)
    client = _FakeClient(response={"id": "999", "name": "Campanha B", "status": "PAUSED"})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user=None, operation="get_campaign", parameters={"campaign_id": "999"})

    assert result.success is True
    assert result.data["id"] == "999"
    assert client.calls == [("get_campaign", {"campaign_id": "999"})]


def test_get_insights_defaults_to_account_level(settings):
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"campaign_id": "1", "spend": "10.5", "impressions": "100"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user=None, operation="get_insights", parameters={})

    assert result.success is True
    assert result.metadata["count"] == 1
    assert client.calls == [("get_insights", {"object_id": None, "date_preset": None, "time_range": None})]


def test_get_insights_requires_since_and_until_together(settings):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user=None, operation="get_insights", parameters={"since": "2026-01-01"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_get_insights_with_campaign_and_date_range(settings):
    _configured_settings(settings)
    client = _FakeClient(response={"data": []})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(
        user=None,
        operation="get_insights",
        parameters={"campaign_id": "42", "since": "2026-01-01", "until": "2026-01-31"},
    )

    assert result.success is True
    assert client.calls == [
        (
            "get_insights",
            {
                "object_id": "42",
                "date_preset": None,
                "time_range": {"since": "2026-01-01", "until": "2026-01-31"},
            },
        )
    ]


def test_api_error_maps_auth_error_for_expired_token(settings):
    _configured_settings(settings)
    error = FacebookAdsAPIError(401, {"error": {"message": "Token expirado", "code": 190}})
    adapter = FacebookAdsAdapter(client=_FakeClient(error=error))

    result = adapter.execute(user=None, operation="list_campaigns", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.AUTH_ERROR


def test_api_error_maps_rate_limit(settings):
    _configured_settings(settings)
    error = FacebookAdsAPIError(429, {"error": {"message": "Too many calls"}})
    adapter = FacebookAdsAdapter(client=_FakeClient(error=error))

    result = adapter.execute(user=None, operation="get_insights", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.RATE_LIMIT


def test_execute_unsupported_operation(settings):
    _configured_settings(settings)
    adapter = FacebookAdsAdapter(client=_FakeClient())

    result = adapter.execute(user=None, operation="delete_campaign", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_list_ad_accounts_success(settings):
    _configured_settings(settings)
    client = _FakeClient(response={"data": [{"id": "act_123", "name": "Minha Conta"}]})
    adapter = FacebookAdsAdapter(client=client)

    result = adapter.execute(user=None, operation="list_ad_accounts", parameters={})

    assert result.success is True
    assert result.data == [{"id": "act_123", "name": "Minha Conta"}]
