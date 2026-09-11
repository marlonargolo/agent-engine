"""
Cliente HTTP fino para a Meta Marketing API (Facebook Ads).

Este módulo NÃO conhece regras de negócio do agente — apenas encapsula as
chamadas HTTP para a Graph API. O FacebookAdsAdapter (adapter.py) é quem
traduz isso para o contrato IntegrationAdapter/ToolResult.

Documentação oficial usada:
  https://developers.facebook.com/docs/marketing-api/reference/ad-campaign-group
  https://developers.facebook.com/docs/marketing-api/insights
"""
from __future__ import annotations

import requests

DEFAULT_CAMPAIGN_FIELDS = (
    "id,name,status,effective_status,objective,daily_budget,lifetime_budget,"
    "start_time,stop_time,created_time,updated_time"
)

DEFAULT_INSIGHTS_FIELDS = (
    "campaign_id,campaign_name,spend,impressions,clicks,ctr,cpc,cpm,reach,"
    "frequency,actions,date_start,date_stop"
)


class FacebookAdsAPIError(Exception):
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self.payload = payload
        message = payload.get("error", {}).get("message") if isinstance(payload, dict) else str(payload)
        super().__init__(f"Facebook Ads API error {status_code}: {message}")


class FacebookAdsClient:
    def __init__(self, access_token: str, ad_account_id: str, base_url: str, api_version: str) -> None:
        self._access_token = access_token
        self._ad_account_id = self._normalize_account_id(ad_account_id)
        self._base_url = base_url.rstrip("/")
        self._api_version = api_version

    @staticmethod
    def _normalize_account_id(ad_account_id: str) -> str:
        ad_account_id = (ad_account_id or "").strip()
        if ad_account_id and not ad_account_id.startswith("act_"):
            return f"act_{ad_account_id}"
        return ad_account_id

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{self._api_version}/{path}"

    def _get(self, path: str, params: dict, timeout: float = 15.0) -> dict:
        response = requests.get(
            self._url(path),
            params={**params, "access_token": self._access_token},
            timeout=timeout,
        )
        return self._parse(response)

    def get_ad_account(self, fields: str = "id,name,account_status,currency,timezone_name") -> dict:
        return self._get(self._ad_account_id, {"fields": fields})

    def list_ad_accounts(self, fields: str = "id,name,account_status,currency") -> dict:
        return self._get("me/adaccounts", {"fields": fields, "limit": 100})

    def list_campaigns(self, status_filter: list[str] | None, fields: str = DEFAULT_CAMPAIGN_FIELDS, limit: int = 100) -> dict:
        params = {"fields": fields, "limit": limit}
        if status_filter:
            params["effective_status"] = str(status_filter).replace("'", '"')
        return self._get(f"{self._ad_account_id}/campaigns", params)

    def get_campaign(self, campaign_id: str, fields: str = DEFAULT_CAMPAIGN_FIELDS) -> dict:
        return self._get(campaign_id, {"fields": fields})

    def get_insights(
        self,
        object_id: str | None,
        fields: str = DEFAULT_INSIGHTS_FIELDS,
        date_preset: str | None = None,
        time_range: dict | None = None,
        level: str = "campaign",
    ) -> dict:
        target = object_id or self._ad_account_id
        params: dict = {"fields": fields, "level": level, "limit": 100}
        if time_range:
            params["time_range"] = str(time_range).replace("'", '"')
        elif date_preset:
            params["date_preset"] = date_preset
        else:
            params["date_preset"] = "last_7d"
        return self._get(f"{target}/insights", params)

    @staticmethod
    def _parse(response: "requests.Response") -> dict:
        try:
            payload = response.json()
        except ValueError:
            payload = {"raw": response.text}
        if response.status_code >= 400:
            raise FacebookAdsAPIError(response.status_code, payload)
        return payload
