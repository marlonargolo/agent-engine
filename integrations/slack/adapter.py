"""
SlackAdapter — integração REAL com Slack Web API (§9, §16 Fase 2).

Documentação oficial usada:
  https://api.slack.com/methods/conversations.list
  https://api.slack.com/methods/conversations.history
  https://api.slack.com/methods/conversations.replies
  https://api.slack.com/methods/search.messages
  https://api.slack.com/methods/chat.postMessage

Usa o user token (xoxp-) armazenado no OAuthToken da integração
provider='slack', name='slack'. Slack não expira user tokens por padrão
(sem token rotation habilitado), então não há refresh automático aqui —
documentado explicitamente (ver SLACK.md).
"""
from __future__ import annotations

import logging

import requests

from core.models import Integration
from integrations.base import ErrorCode, IntegrationAdapter, RiskLevel, ToolCapability, ToolResult
from integrations.models import OAuthToken

logger = logging.getLogger("integrations")

SLACK_API_BASE = "https://slack.com/api"


class SlackAdapter(IntegrationAdapter):
    provider = "slack"
    name = "slack"

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="slack.list_conversations",
                description="Lista canais/conversas que o usuário tem acesso.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="channels:read",
            ),
            ToolCapability(
                name="slack.search",
                description="Busca mensagens no workspace usando a sintaxe de busca do Slack.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="search:read",
                parameters_schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            ),
            ToolCapability(
                name="slack.read",
                description="Lê o histórico recente de um canal.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="channels:history",
                parameters_schema={"type": "object", "properties": {"channel_id": {"type": "string"}}, "required": ["channel_id"]},
            ),
            ToolCapability(
                name="slack.replies",
                description="Recupera as respostas de uma thread específica.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="channels:history",
                parameters_schema={
                    "type": "object",
                    "properties": {"channel_id": {"type": "string"}, "thread_ts": {"type": "string"}},
                    "required": ["channel_id", "thread_ts"],
                },
            ),
            ToolCapability(
                name="slack.send",
                description="Envia uma mensagem para um canal. Sempre exige aprovação.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="chat:write",
                parameters_schema={
                    "type": "object",
                    "properties": {"channel_id": {"type": "string"}, "text": {"type": "string"}},
                    "required": ["channel_id", "text"],
                },
            ),
        ]

    def _get_token(self, user) -> str | None:
        try:
            integration = Integration.objects.get(user=user, provider="slack", name="slack")
            return integration.oauth_token.access_token
        except (Integration.DoesNotExist, OAuthToken.DoesNotExist):
            return None

    def connect(self, user) -> ToolResult:
        token = self._get_token(user)
        if not token:
            return ToolResult.fail(self.name, "connect", ErrorCode.AUTH_ERROR, "Slack não conectado. Ver SLACK.md.")
        return ToolResult.ok(self.name, "connect", data={"connected": True})

    def disconnect(self, user) -> ToolResult:
        deleted, _ = Integration.objects.filter(user=user, provider="slack", name="slack").delete()
        return ToolResult.ok(self.name, "disconnect", data={"disconnected": deleted > 0})

    def health_check(self, user) -> ToolResult:
        token = self._get_token(user)
        if not token:
            return ToolResult.fail(self.name, "health_check", ErrorCode.INTEGRATION_UNAVAILABLE, "Slack não conectado.")
        response = requests.get(f"{SLACK_API_BASE}/auth.test", headers={"Authorization": f"Bearer {token}"}, timeout=10)
        payload = response.json()
        if payload.get("ok"):
            return ToolResult.ok(self.name, "health_check", data={"status": "connected", "team": payload.get("team")})
        return ToolResult.fail(self.name, "health_check", ErrorCode.AUTH_ERROR, payload.get("error", "erro desconhecido"))

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        token = self._get_token(user)
        if not token:
            return ToolResult.fail(self.name, operation, ErrorCode.INTEGRATION_UNAVAILABLE, "Slack não está conectado para este usuário.")
        headers = {"Authorization": f"Bearer {token}"}

        if operation == "list_conversations":
            return self._list_conversations(headers)
        if operation == "search":
            return self._search(headers, parameters)
        if operation == "read":
            return self._read(headers, parameters)
        if operation == "replies":
            return self._replies(headers, parameters)
        if operation == "send":
            return self._send(headers, parameters)

        return ToolResult.fail(self.name, operation, ErrorCode.NOT_SUPPORTED, f"Operação '{operation}' não suportada.")

    # ------------------------------------------------------------------
    def _list_conversations(self, headers: dict) -> ToolResult:
        response = requests.get(
            f"{SLACK_API_BASE}/conversations.list",
            headers=headers,
            params={"limit": 100, "types": "public_channel,private_channel"},
            timeout=15,
        )
        payload = response.json()
        if not payload.get("ok"):
            return self._map_error(payload, "list_conversations")
        channels = [
            {"id": c["id"], "name": c.get("name"), "is_member": c.get("is_member", False)}
            for c in payload.get("channels", [])
        ]
        return ToolResult.ok(self.name, "list_conversations", data=channels, metadata={"count": len(channels)})

    def _search(self, headers: dict, parameters: dict) -> ToolResult:
        query = parameters.get("query")
        if not query:
            return ToolResult.fail(self.name, "search", ErrorCode.VALIDATION_ERROR, "'query' é obrigatório.")
        response = requests.get(
            f"{SLACK_API_BASE}/search.messages", headers=headers, params={"query": query, "count": 20}, timeout=15
        )
        payload = response.json()
        if not payload.get("ok"):
            return self._map_error(payload, "search")
        matches = payload.get("messages", {}).get("matches", [])
        results = [
            {
                "channel": m.get("channel", {}).get("name"),
                "user": m.get("username") or m.get("user"),
                "text": m.get("text"),
                "ts": m.get("ts"),
                "permalink": m.get("permalink"),
            }
            for m in matches
        ]
        return ToolResult.ok(self.name, "search", data=results, metadata={"count": len(results), "query": query})

    def _read(self, headers: dict, parameters: dict) -> ToolResult:
        channel_id = parameters.get("channel_id")
        if not channel_id:
            return ToolResult.fail(self.name, "read", ErrorCode.VALIDATION_ERROR, "'channel_id' é obrigatório.")
        response = requests.get(
            f"{SLACK_API_BASE}/conversations.history",
            headers=headers,
            params={"channel": channel_id, "limit": parameters.get("limit", 20)},
            timeout=15,
        )
        payload = response.json()
        if not payload.get("ok"):
            return self._map_error(payload, "read")
        messages = [self._normalize_message(m) for m in payload.get("messages", [])]
        return ToolResult.ok(self.name, "read", data=messages, metadata={"count": len(messages)})

    def _replies(self, headers: dict, parameters: dict) -> ToolResult:
        channel_id = parameters.get("channel_id")
        thread_ts = parameters.get("thread_ts")
        if not channel_id or not thread_ts:
            return ToolResult.fail(self.name, "replies", ErrorCode.VALIDATION_ERROR, "'channel_id' e 'thread_ts' são obrigatórios.")
        response = requests.get(
            f"{SLACK_API_BASE}/conversations.replies",
            headers=headers,
            params={"channel": channel_id, "ts": thread_ts},
            timeout=15,
        )
        payload = response.json()
        if not payload.get("ok"):
            return self._map_error(payload, "replies")
        messages = [self._normalize_message(m) for m in payload.get("messages", [])]
        return ToolResult.ok(self.name, "replies", data=messages, metadata={"count": len(messages)})

    def _send(self, headers: dict, parameters: dict) -> ToolResult:
        channel_id = parameters.get("channel_id")
        text = parameters.get("text")
        if not channel_id or not text:
            return ToolResult.fail(self.name, "send", ErrorCode.VALIDATION_ERROR, "'channel_id' e 'text' são obrigatórios.")
        response = requests.post(
            f"{SLACK_API_BASE}/chat.postMessage",
            headers=headers,
            json={"channel": channel_id, "text": text},
            timeout=15,
        )
        payload = response.json()
        if not payload.get("ok"):
            return self._map_error(payload, "send")
        return ToolResult.ok(self.name, "send", data={"ts": payload.get("ts"), "channel": payload.get("channel")})

    @staticmethod
    def _normalize_message(raw: dict) -> dict:
        return {
            "user": raw.get("user"),
            "text": raw.get("text"),
            "ts": raw.get("ts"),
            "thread_ts": raw.get("thread_ts"),
        }

    @staticmethod
    def _map_error(payload: dict, operation: str) -> ToolResult:
        error = payload.get("error", "unknown_error")
        code_map = {
            "invalid_auth": ErrorCode.AUTH_ERROR,
            "not_authed": ErrorCode.AUTH_ERROR,
            "token_expired": ErrorCode.AUTH_ERROR,
            "account_inactive": ErrorCode.AUTH_ERROR,
            "missing_scope": ErrorCode.PERMISSION_DENIED,
            "channel_not_found": ErrorCode.NOT_FOUND,
            "ratelimited": ErrorCode.RATE_LIMIT,
        }
        code = code_map.get(error, ErrorCode.EXTERNAL_SERVICE_ERROR)
        logger.warning("slack_api_error", extra={"tool": "slack", "operation": operation, "error": error})
        return ToolResult.fail("slack", operation, code, f"Slack API retornou erro: {error}")
