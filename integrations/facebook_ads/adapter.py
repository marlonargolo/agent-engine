"""
FacebookAdsAdapter — integração REAL com a Meta Marketing API (Facebook Ads).

Suporta DUAS formas de um usuário (cliente) conectar a própria conta de
anúncios, sem precisar de papel de desenvolvedor aprovado no nosso App do
Facebook Developers (identidade que a Meta pode recusar verificar):

1. **Compartilhamento via Business Manager** (recomendado — não depende de
   aprovação nenhuma da Meta): o cliente compartilha a própria conta de
   anúncios com o nosso Business Manager (Configurações do Negócio > Contas
   de anúncios > Adicionar parceiro). O token de sistema desta instalação
   (`FACEBOOK_ADS_ACCESS_TOKEN`) passa a enxergar a conta dele. O cliente só
   precisa informar o ID da conta via `facebook_ads.set_ad_account` — isso é
   persistido em `core.models.Integration.external_account_id`.

2. **Login do Facebook (OAuth) por usuário**: o cliente autoriza nosso App
   diretamente (ver `integrations/facebook_oauth/`), concedendo `ads_read`
   sobre a própria conta. Gera um `OAuthToken` por usuário, como Google/Slack.
   Pode exigir Revisão do App (App Review) da Meta para `ads_read` em Acesso
   Avançado — processo separado da verificação de conta de desenvolvedor.

A resolução de credenciais (`_resolve_credentials`) prioriza OAuth quando
presente, cai para o token de sistema + conta registrada quando só a opção
1 foi usada, e por fim cai para a configuração global (.env) — instalação
single-tenant/testes, comportamento anterior a este multi-tenant.

Somente operações de leitura (§7): a IA recebe dados de campanhas e
métricas de desempenho, mas não cria, edita, pausa nem exclui campanhas
nesta versão — evita ações de Nível 3 (execução) sem um fluxo de
aprovação dedicado para gasto de anúncios.

Documentação oficial usada:
  https://developers.facebook.com/docs/marketing-api/reference/ad-campaign-group
  https://developers.facebook.com/docs/marketing-api/insights
  https://developers.facebook.com/docs/marketing-api/business-manager/guides/manage-access
"""
from __future__ import annotations

import logging

from django.conf import settings

from core.models import Integration
from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)
from integrations.facebook_ads.client import FacebookAdsAPIError, FacebookAdsClient
from integrations.facebook_oauth.token_service import NoValidTokenError, get_valid_access_token

logger = logging.getLogger("integrations")


class FacebookAdsAdapter(IntegrationAdapter):
    provider = "meta"
    name = "facebook_ads"

    def __init__(self, client: FacebookAdsClient | None = None) -> None:
        self._client = client

    def _get_integration(self, user) -> Integration | None:
        if user is None:
            return None
        return Integration.objects.filter(user=user, provider=self.provider, name=self.name).first()

    def _resolve_access_token(self, user) -> str | None:
        """Token para operações que não dependem de uma conta específica já
        registrada (ex.: list_ad_accounts, usado para o cliente descobrir o
        ID da própria conta antes de registrá-la)."""
        integration = self._get_integration(user)
        if integration is not None and getattr(integration, "oauth_token", None) is not None:
            try:
                return get_valid_access_token(user, self.name)
            except NoValidTokenError:
                pass
        return settings.FACEBOOK_ADS_ACCESS_TOKEN or None

    def _resolve_credentials(self, user) -> tuple[str, str] | None:
        """Retorna (access_token, ad_account_id) para este usuário, ou None
        se nenhuma conta estiver conectada. Ver docstring da classe para a
        ordem de prioridade entre OAuth, Business Manager e config global."""
        integration = self._get_integration(user)
        if integration is not None and integration.external_account_id:
            oauth_token = getattr(integration, "oauth_token", None)
            if oauth_token is not None:
                try:
                    return get_valid_access_token(user, self.name), integration.external_account_id
                except NoValidTokenError:
                    return None
            if settings.FACEBOOK_ADS_ACCESS_TOKEN:
                return settings.FACEBOOK_ADS_ACCESS_TOKEN, integration.external_account_id

        if settings.FACEBOOK_ADS_ACCESS_TOKEN and settings.FACEBOOK_ADS_AD_ACCOUNT_ID:
            return settings.FACEBOOK_ADS_ACCESS_TOKEN, settings.FACEBOOK_ADS_AD_ACCOUNT_ID
        return None

    def _get_client(self, access_token: str, ad_account_id: str) -> FacebookAdsClient:
        if self._client is not None:
            return self._client
        return FacebookAdsClient(
            access_token=access_token,
            ad_account_id=ad_account_id,
            base_url=settings.FACEBOOK_GRAPH_BASE_URL,
            api_version=settings.FACEBOOK_ADS_API_VERSION,
        )

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="facebook_ads.set_ad_account",
                description=(
                    "Registra qual conta de anúncios do Facebook este usuário quer consultar. "
                    "Use depois que o usuário compartilhar a conta com nosso Business Manager "
                    "ou conectar via Login do Facebook, e informar (ou escolher a partir de "
                    "facebook_ads.list_ad_accounts) o ID da conta."
                ),
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "ad_account_id": {"type": "string", "description": "ID da conta de anúncios (com ou sem prefixo 'act_')."},
                    },
                    "required": ["ad_account_id"],
                },
            ),
            ToolCapability(
                name="facebook_ads.list_campaigns",
                description=(
                    "Lista as campanhas da conta de anúncios do Facebook Ads conectada por este "
                    "usuário, com status, objetivo e orçamento de cada uma."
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
                description=(
                    "Lista as contas de anúncios do Facebook acessíveis pelo usuário (via Login "
                    "do Facebook conectado) ou pelo nosso Business Manager — útil para o usuário "
                    "descobrir o ID da própria conta antes de conectá-la com facebook_ads.set_ad_account."
                ),
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="ads_read",
                parameters_schema={"type": "object", "properties": {}, "required": []},
            ),
        ]

    def connect(self, user) -> ToolResult:
        if self._resolve_credentials(user) is None:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: nenhuma conta de anúncios do Facebook conectada para este usuário.",
            )
        return ToolResult.ok(source=self.name, operation="connect", data={"connected": True})

    def disconnect(self, user) -> ToolResult:
        deleted = 0
        if user is not None:
            deleted, _ = Integration.objects.filter(user=user, provider=self.provider, name=self.name).delete()
        return ToolResult.ok(source=self.name, operation="disconnect", data={"disconnected": deleted > 0})

    def health_check(self, user) -> ToolResult:
        credentials = self._resolve_credentials(user)
        if credentials is None:
            return ToolResult.fail(
                source=self.name,
                operation="health_check",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: nenhuma conta de anúncios do Facebook conectada para este usuário.",
            )
        access_token, ad_account_id = credentials
        try:
            self._get_client(access_token, ad_account_id).get_ad_account()
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "health_check")
        return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if operation == "set_ad_account":
            return self._set_ad_account(user, parameters)
        if operation == "list_ad_accounts":
            return self._list_ad_accounts(user)

        credentials = self._resolve_credentials(user)
        if credentials is None:
            return ToolResult.fail(
                source=self.name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message=(
                    "Nenhuma conta de anúncios do Facebook conectada para este usuário. Peça para "
                    "ele compartilhar a conta com nosso Business Manager (ou conectar via Login do "
                    "Facebook) e depois informar o ID da conta com facebook_ads.set_ad_account."
                ),
            )
        access_token, ad_account_id = credentials

        if operation == "list_campaigns":
            return self._list_campaigns(access_token, ad_account_id, parameters)
        if operation == "get_campaign":
            return self._get_campaign(access_token, ad_account_id, parameters)
        if operation == "get_insights":
            return self._get_insights(access_token, ad_account_id, parameters)
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo FacebookAdsAdapter.",
        )

    # ------------------------------------------------------------------
    # Operações reais
    # ------------------------------------------------------------------

    def _set_ad_account(self, user, parameters: dict) -> ToolResult:
        if user is None:
            return ToolResult.fail(self.name, "set_ad_account", ErrorCode.VALIDATION_ERROR, "Usuário não identificado.")
        ad_account_id = parameters.get("ad_account_id")
        if not ad_account_id:
            return ToolResult.fail(self.name, "set_ad_account", ErrorCode.VALIDATION_ERROR, "'ad_account_id' é obrigatório.")

        from django.db import IntegrityError

        try:
            integration, _created = Integration.objects.update_or_create(
                user=user, provider=self.provider, name=self.name,
                defaults={
                    "external_account_id": ad_account_id,
                    "status": Integration.Status.CONNECTED,
                },
            )
        except IntegrityError:
            return ToolResult.fail(
                self.name, "set_ad_account", ErrorCode.VALIDATION_ERROR,
                "Essa conta de anúncios já está conectada a outro usuário.",
            )

        if integration.auth_type == Integration.AuthType.NONE:
            integration.auth_type = Integration.AuthType.API_KEY
            integration.save(update_fields=["auth_type", "updated_at"])

        return ToolResult.ok(self.name, "set_ad_account", data={"ad_account_id": integration.external_account_id})

    def _list_campaigns(self, access_token: str, ad_account_id: str, parameters: dict) -> ToolResult:
        status_filter = parameters.get("status_filter")
        try:
            payload = self._get_client(access_token, ad_account_id).list_campaigns(status_filter=status_filter)
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "list_campaigns")
        campaigns = payload.get("data", [])
        return ToolResult.ok(self.name, "list_campaigns", data=campaigns, metadata={"count": len(campaigns)})

    def _get_campaign(self, access_token: str, ad_account_id: str, parameters: dict) -> ToolResult:
        campaign_id = parameters.get("campaign_id")
        if not campaign_id:
            return ToolResult.fail(self.name, "get_campaign", ErrorCode.VALIDATION_ERROR, "'campaign_id' é obrigatório.")
        try:
            payload = self._get_client(access_token, ad_account_id).get_campaign(campaign_id)
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "get_campaign")
        return ToolResult.ok(self.name, "get_campaign", data=payload)

    def _get_insights(self, access_token: str, ad_account_id: str, parameters: dict) -> ToolResult:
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
            payload = self._get_client(access_token, ad_account_id).get_insights(
                object_id=campaign_id, date_preset=date_preset, time_range=time_range
            )
        except FacebookAdsAPIError as exc:
            return self._map_error(exc, "get_insights")
        insights = payload.get("data", [])
        return ToolResult.ok(self.name, "get_insights", data=insights, metadata={"count": len(insights)})

    def _list_ad_accounts(self, user) -> ToolResult:
        access_token = self._resolve_access_token(user)
        if not access_token:
            return ToolResult.fail(
                self.name, "list_ad_accounts", ErrorCode.INTEGRATION_UNAVAILABLE,
                "Nenhum token disponível: conecte via Login do Facebook ou peça para o "
                "administrador configurar FACEBOOK_ADS_ACCESS_TOKEN (token de sistema).",
            )
        try:
            payload = self._get_client(access_token, "").list_ad_accounts()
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
