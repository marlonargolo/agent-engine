"""
GmailAdapter — integração REAL com Gmail API v1 (§8 Fase 2, §16 Fase 1).

Documentação oficial usada:
  https://developers.google.com/gmail/api/reference/rest/v1/users.messages
  https://developers.google.com/gmail/api/reference/rest/v1/users.threads

gmail.search e gmail.thread são obrigatórios (leitura); gmail.send está
implementado mas SEMPRE marcado como requires_approval=True.
"""
from __future__ import annotations

import base64
import logging
from email.mime.text import MIMEText

import requests

from integrations.base import ErrorCode, IntegrationAdapter, RiskLevel, ToolCapability, ToolResult
from integrations.google_oauth.token_service import NoValidTokenError, get_valid_access_token

logger = logging.getLogger("integrations")

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailAdapter(IntegrationAdapter):
    provider = "google"
    name = "gmail"

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="gmail.search",
                description="Busca mensagens usando a sintaxe de query do Gmail (ex.: 'from:joao after:2026/08/10').",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/gmail.readonly",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Query no formato de busca do Gmail"},
                        "max_results": {"type": "integer"},
                    },
                    "required": ["query"],
                },
            ),
            ToolCapability(
                name="gmail.get",
                description="Recupera uma mensagem específica pelo ID.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/gmail.readonly",
                parameters_schema={"type": "object", "properties": {"message_id": {"type": "string"}}, "required": ["message_id"]},
            ),
            ToolCapability(
                name="gmail.thread",
                description="Recupera uma thread completa (todas as mensagens de uma conversa).",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/gmail.readonly",
                parameters_schema={"type": "object", "properties": {"thread_id": {"type": "string"}}, "required": ["thread_id"]},
            ),
            ToolCapability(
                name="gmail.send",
                description="Envia um e-mail. Sempre exige aprovação prévia do usuário.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/gmail.send",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "to": {"type": "string"},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                    },
                    "required": ["to", "subject", "body"],
                },
            ),
        ]

    def connect(self, user) -> ToolResult:
        try:
            get_valid_access_token(user, "gmail")
            return ToolResult.ok(self.name, "connect", data={"connected": True})
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, "connect", ErrorCode.AUTH_ERROR, str(exc))

    def disconnect(self, user) -> ToolResult:
        from core.models import Integration

        deleted, _ = Integration.objects.filter(user=user, provider="google", name="gmail").delete()
        return ToolResult.ok(self.name, "disconnect", data={"disconnected": deleted > 0})

    def health_check(self, user) -> ToolResult:
        try:
            token = get_valid_access_token(user, "gmail")
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, "health_check", ErrorCode.INTEGRATION_UNAVAILABLE, str(exc))
        response = requests.get(f"{GMAIL_API_BASE}/profile", headers={"Authorization": f"Bearer {token}"}, timeout=10)
        if response.status_code == 200:
            return ToolResult.ok(self.name, "health_check", data={"status": "connected"})
        return self._map_error_response(response, "health_check")

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        try:
            access_token = get_valid_access_token(user, "gmail")
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, operation, ErrorCode.INTEGRATION_UNAVAILABLE, str(exc))

        headers = {"Authorization": f"Bearer {access_token}"}

        if operation == "search":
            return self._search(headers, parameters)
        if operation == "get":
            return self._get(headers, parameters)
        if operation == "thread":
            return self._thread(headers, parameters)
        if operation == "send":
            return self._send(headers, parameters)

        return ToolResult.fail(self.name, operation, ErrorCode.NOT_SUPPORTED, f"Operação '{operation}' não suportada.")

    # ------------------------------------------------------------------
    def _search(self, headers: dict, parameters: dict) -> ToolResult:
        query = parameters.get("query")
        if not query:
            return ToolResult.fail(self.name, "search", ErrorCode.VALIDATION_ERROR, "'query' é obrigatório.")
        max_results = min(int(parameters.get("max_results", 10)), 25)

        list_resp = requests.get(
            f"{GMAIL_API_BASE}/messages",
            headers=headers,
            params={"q": query, "maxResults": max_results},
            timeout=15,
        )
        if list_resp.status_code != 200:
            return self._map_error_response(list_resp, "search")

        ids = [m["id"] for m in list_resp.json().get("messages", [])]
        messages = []
        for msg_id in ids:
            detail = requests.get(
                f"{GMAIL_API_BASE}/messages/{msg_id}",
                headers=headers,
                params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
                timeout=15,
            )
            if detail.status_code == 200:
                messages.append(self._normalize_message(detail.json()))
        return ToolResult.ok(self.name, "search", data=messages, metadata={"count": len(messages), "query": query})

    def _get(self, headers: dict, parameters: dict) -> ToolResult:
        message_id = parameters.get("message_id")
        if not message_id:
            return ToolResult.fail(self.name, "get", ErrorCode.VALIDATION_ERROR, "'message_id' é obrigatório.")
        response = requests.get(f"{GMAIL_API_BASE}/messages/{message_id}", headers=headers, params={"format": "full"}, timeout=15)
        if response.status_code != 200:
            return self._map_error_response(response, "get")
        return ToolResult.ok(self.name, "get", data=self._normalize_message(response.json(), include_body=True))

    def _thread(self, headers: dict, parameters: dict) -> ToolResult:
        thread_id = parameters.get("thread_id")
        if not thread_id:
            return ToolResult.fail(self.name, "thread", ErrorCode.VALIDATION_ERROR, "'thread_id' é obrigatório.")
        response = requests.get(f"{GMAIL_API_BASE}/threads/{thread_id}", headers=headers, params={"format": "full"}, timeout=15)
        if response.status_code != 200:
            return self._map_error_response(response, "thread")
        raw = response.json()
        messages = [self._normalize_message(m, include_body=True) for m in raw.get("messages", [])]
        return ToolResult.ok(self.name, "thread", data={"thread_id": thread_id, "messages": messages})

    def _send(self, headers: dict, parameters: dict) -> ToolResult:
        for field in ("to", "subject", "body"):
            if not parameters.get(field):
                return ToolResult.fail(self.name, "send", ErrorCode.VALIDATION_ERROR, f"'{field}' é obrigatório.")

        mime = MIMEText(parameters["body"])
        mime["to"] = parameters["to"]
        mime["subject"] = parameters["subject"]
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()

        response = requests.post(
            f"{GMAIL_API_BASE}/messages/send",
            headers={**headers, "Content-Type": "application/json"},
            json={"raw": raw},
            timeout=15,
        )
        if response.status_code not in (200, 202):
            return self._map_error_response(response, "send")
        return ToolResult.ok(self.name, "send", data={"message_id": response.json().get("id")})

    @staticmethod
    def _normalize_message(raw: dict, include_body: bool = False) -> dict:
        headers_list = raw.get("payload", {}).get("headers", [])
        headers_map = {h["name"]: h["value"] for h in headers_list}
        result = {
            "id": raw.get("id"),
            "thread_id": raw.get("threadId"),
            "snippet": raw.get("snippet"),
            "subject": headers_map.get("Subject"),
            "from": headers_map.get("From"),
            "date": headers_map.get("Date"),
        }
        if include_body:
            result["body"] = GmailAdapter._extract_body(raw.get("payload", {}))
        return result

    @staticmethod
    def _extract_body(payload: dict) -> str:
        if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(payload["body"]["data"]).decode(errors="replace")
        for part in payload.get("parts", []) or []:
            body = GmailAdapter._extract_body(part)
            if body:
                return body
        return ""

    @staticmethod
    def _map_error_response(response: requests.Response, operation: str) -> ToolResult:
        status = response.status_code
        code = {
            401: ErrorCode.AUTH_ERROR,
            403: ErrorCode.PERMISSION_DENIED,
            404: ErrorCode.NOT_FOUND,
            429: ErrorCode.RATE_LIMIT,
        }.get(status, ErrorCode.EXTERNAL_SERVICE_ERROR if status >= 500 else ErrorCode.UNKNOWN_ERROR)
        logger.warning("gmail_api_error", extra={"tool": "gmail", "operation": operation, "status": status})
        return ToolResult.fail("gmail", operation, code, f"Gmail API retornou HTTP {status}: {response.text[:300]}")
