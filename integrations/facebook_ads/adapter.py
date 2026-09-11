"""
FacebookAdsAdapter — integração REAL com a Meta Marketing API (Facebook Ads).

Padrão de autenticação: token de acesso estático (token permanente de
usuário do sistema) + ID de conta de anúncios configurados via ambiente,
igual ao WhatsAppAdapter — não um fluxo OAuth por usuário, já que este
agente opera sobre uma conta de anúncios da própria empresa, não sobre
contas de terceiros.

Somente operações de leitura (§7): a IA recebe dados de campanhas e
métricas de desempenho, mas não cria, edita, pausa nem exclui campanhas
nesta versão — evita ações de Nível 3 (execução) sem um fluxo de
aprovação dedicado para gasto de anúncios.

Documentação oficial usada:
  https://developers.facebook.com/docs/marketing-api/reference/ad-campaign-group
  https://developers.facebook.com/docs/marketing-api/insights
"""
from __future__ import annotations

import logging

from django.conf import settings

from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)
from integrations.facebook_ads.client import FacebookAdsAPIError, FacebookAdsClient

logger = logging.getLogger("integrations")


class FacebookAdsAdapter(IntegrationAdapter):
    provider = "meta"
    name = "facebook_ads"

    def __init__(self, client: FacebookAdsClient | None = None) -> None:
        self._client = client

    @property
    def _configured(self) -> bool:
        # Verificado a cada chamada (não em cache no __init__): este adapter
        # é um singleton de processo (registrado em integrations/apps.py),
        # então precisa refletir a configuração atual, não a do startup.
        return bool(settings.FACEBOOK_ADS_ACCESS_TOKEN and settings.FACEBOOK_ADS_AD_ACCOUNT_ID)

    def _get_client(self) -> FacebookAdsClient:
        if self._client is not None:
            return self._client
        return FacebookAdsClient(
            access_token=settings.FACEBOOK_ADS_ACCESS_TOKEN,
            ad_account_id=settings.FACEBOOK_ADS_AD_ACCOUNT_ID,
            base_url=settings.FACEBOOK_GRAPH_BASE_URL,
            api_version=settings.FACEBOOK_ADS_API_VERSION,
        )

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="facebook_ads.list_campaigns",
                description=(
                    "Lista as campanhas da conta de anúncios do Facebook Ads configurada, "
                    "com status, objetivo e orçamento de cada uma."
                ),
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="ads_read",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "status_filter": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Filtra por effective_status (ex.: ACTIVE, PAUSED, "
                                "ARCHIVED, DELETED). Omitir para listar todas."
                            ),
                        },
                    },
                    "required": [],
                },
            ),
            ToolCapability(
                name="facebook_ads.get_campaign",
                description="Recupera os detalhes de uma campanha específica pelo id.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="ads_read",
                parameters_schema={
                    "type": "object",
                    "properties": {"campaign_id": {"type": "string"}},
                    "required": ["campaign_id"],
                },
            ),
            ToolCapability(
                name="facebook_ads.get_insights",
                description=(
                    "Retorna métricas de desempenho (gasto, impressões, cliques, CTR, CPC, "
                    "CPM, alcance, conversões) da conta de anúncios ou de uma campanha "
                    "específica, em um período informado."
                ),
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="ads_read",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "campaign_id": {
                            "type": "string",
                            "description": "Se informado, retorna insights só dessa campanha. Se omitido, retorna insights de todas as campanhas da conta.",
                        },
                        "date_preset": {
                            "type": "string",
                            "description": "Período pré-definido da Meta (ex.: today, yesterday, last_7d, last_14d, last_30d, this_month, last_month). Padrão: last_7d.",
                        },
                        "since": {"type": "string", "description": "Início do período, formato YYYY-MM-DD. Usar junto com 'until'."},
                        "until": {"type": "string", "description": "Fim do período, formato YYYY-MM-DD. Usar junto com 'since'."},
                    },
                    "required": [],
                },
            ),
            ToolCapability(
                name="facebook_ads.list_ad_accounts",
                description="Lista as contas de anúncios do Facebook acessíveis pelo token configurado.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="ads_read",
                parameters_schema={"type": "object", "properties": {}, "required": []},
            ),
        ]

    def connect(self, user) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: FACEBOOK_ADS_ACCESS_TOKEN/FACEBOOK_ADS_AD_ACCOUNT_ID ausentes.",
            )
        return ToolResult.ok(source=self.name, operation="connect", data={"connected": True})

    def disconnect(self, user) -> ToolResult:
        return ToolResult.ok(source=self.name, operation="disconnect", data={"disconnected": True})

    def health_check(self, user) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation="health_check",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: credenciais do Facebook Ads não configuradas.",
            )
        try:
            self._get_client().get_ad_account()
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "health_check")
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if not self._configured:
            return ToolResult.fail(
                source=self.name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message="Facebook Ads não está configurado nesta instalação.",
            )
        if operation == "list_campaigns":
            return self._list_campaigns(parameters)
        if operation == "get_campaign":
            return self._get_campaign(parameters)
        if operation == "get_insights":
            return self._get_insights(parameters)
        if operation == "list_ad_accounts":
            return self._list_ad_accounts()
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo FacebookAdsAdapter.",
        )

    # ------------------------------------------------------------------
    # Operações reais
    # ------------------------------------------------------------------

    def _list_campaigns(self, parameters: dict) -> ToolResult:
        status_filter = parameters.get("status_filter")
        try:
            payload = self._get_client().list_campaigns(status_filter=status_filter)
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "list_campaigns")
        campaigns = payload.get("data", [])
        return ToolResult.ok(self.name, "list_campaigns", data=campaigns, metadata={"count": len(campaigns)})

    def _get_campaign(self, parameters: dict) -> ToolResult:
        campaign_id = parameters.get("campaign_id")
        if not campaign_id:
            return ToolResult.fail(self.name, "get_campaign", ErrorCode.VALIDATION_ERROR, "'campaign_id' é obrigatório.")
        try:
            payload = self._get_client().get_campaign(campaign_id)
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "get_campaign")
        return ToolResult.ok(self.name, "get_campaign", data=payload)

    def _get_insights(self, parameters: dict) -> ToolResult:
        campaign_id = parameters.get("campaign_id")
        date_preset = parameters.get("date_preset")
        since = parameters.get("since")
        until = parameters.get("until")

        if (since and not until) or (until and not since):
            return ToolResult.fail(
                self.name, "get_insights", ErrorCode.VALIDATION_ERROR, "'since' e 'until' devem ser informados juntos."
            )

        time_range = {"since": since, "until": until} if since and until else None
        try:
            payload = self._get_client().get_insights(
                object_id=campaign_id, date_preset=date_preset, time_range=time_range
            )
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "get_insights")
        insights = payload.get("data", [])
        return ToolResult.ok(self.name, "get_insights", data=insights, metadata={"count": len(insights)})

    def _list_ad_accounts(self) -> ToolResult:
        try:
            payload = self._get_client().list_ad_accounts()
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "list_ad_accounts")
        accounts = payload.get("data", [])
        return ToolResult.ok(self.name, "list_ad_accounts", data=accounts, metadata={"count": len(accounts)})

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _map_error(exc: FacebookAdsAPIError, operation: str) -> ToolResult:
        status = exc.status_code
        code = {
            401: ErrorCode.AUTH_ERROR,
            403: ErrorCode.PERMISSION_DENIED,
            404: ErrorCode.NOT_FOUND,
            429: ErrorCode.RATE_LIMIT,
        }.get(status, ErrorCode.EXTERNAL_SERVICE_ERROR if status >= 500 else ErrorCode.UNKNOWN_ERROR)
        error_body = exc.payload.get("error", {}) if isinstance(exc.payload, dict) else {}
        if error_body.get("code") == 190:  # OAuthException — token inválido/expirado
            code = ErrorCode.AUTH_ERROR
        logger.warning(
            "facebook_ads_api_error",
            extra={"tool": "facebook_ads", "operation": operation, "status": status},
        )
        return ToolResult.fail(
            "facebook_ads", operation, code, f"Facebook Ads API retornou HTTP {status}: {str(exc)[:300]}"
        )
