"""
CalendarAdapter — integração REAL com Google Calendar API v3 (§18, §12, Etapa 5).

Documentação oficial usada:
  https://developers.google.com/calendar/api/v3/reference/events/list
  https://developers.google.com/calendar/api/v3/reference/events/get
  https://developers.google.com/calendar/api/v3/reference/events/insert
  https://developers.google.com/calendar/api/v3/reference/events/patch
  https://developers.google.com/calendar/api/v3/reference/events/delete
"""
from __future__ import annotations

import logging

import requests
from django.conf import settings

from integrations.base import (
    ErrorCode,
    IntegrationAdapter,
    RiskLevel,
    ToolCapability,
    ToolResult,
)
from integrations.google_oauth.token_service import NoValidTokenError, get_valid_access_token

logger = logging.getLogger("integrations")

CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"


class CalendarAdapter(IntegrationAdapter):
    provider = "google"
    name = "calendar"

    def __init__(self, mock_mode: bool | None = None) -> None:
        configured = bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)
        self.mock_mode = mock_mode if mock_mode is not None else not configured

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="calendar.list",
                description="Lista eventos do usuário em um intervalo de datas (§18).",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar.readonly",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "time_min": {"type": "string", "description": "Início do intervalo, ISO 8601 (ex.: 2026-08-12T00:00:00-03:00)."},
                        "time_max": {"type": "string", "description": "Fim do intervalo, ISO 8601."},
                    },
                    "required": ["time_min", "time_max"],
                },
            ),
            ToolCapability(
                name="calendar.get",
                description="Recupera um evento específico pelo id.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar.readonly",
                parameters_schema={
                    "type": "object",
                    "properties": {"event_id": {"type": "string"}},
                    "required": ["event_id"],
                },
            ),
            ToolCapability(
                name="calendar.create",
                description="Cria um novo evento na agenda do usuário. Requer aprovação explícita antes de executar (§22).",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string", "description": "Título do evento."},
                        "start": {"type": "string", "description": "Início, ISO 8601 com fuso horário."},
                        "end": {"type": "string", "description": "Fim, ISO 8601 com fuso horário."},
                        "attendees": {"type": "array", "items": {"type": "string"}, "description": "E-mails dos participantes."},
                        "description": {"type": "string"},
                    },
                    "required": ["summary", "start", "end"],
                },
            ),
            ToolCapability(
                name="calendar.update",
                description="Atualiza um evento existente. Requer aprovação explícita antes de executar (§22).",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "event_id": {"type": "string"},
                        "summary": {"type": "string"},
                        "start": {"type": "string"},
                        "end": {"type": "string"},
                    },
                    "required": ["event_id"],
                },
            ),
            ToolCapability(
                name="calendar.delete",
                description="Exclui um evento existente. Requer aprovação explícita antes de executar (§22).",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar.events",
                parameters_schema={
                    "type": "object",
                    "properties": {"event_id": {"type": "string"}},
                    "required": ["event_id"],
                },
            ),
        ]

    def connect(self, user) -> ToolResult:
        if self.mock_mode:
            return ToolResult.fail(
                source=self.name,
                operation="connect",
                code=ErrorCode.NOT_SUPPORTED,
                message="OAuth do Google Calendar não configurado. Configure GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET.",
            )
        try:
            get_valid_access_token(user, "calendar")
            return ToolResult.ok(source=self.name, operation="connect", data={"connected": True})
        except NoValidTokenError as exc:
            return ToolResult.fail(source=self.name, operation="connect", code=ErrorCode.AUTH_ERROR, message=str(exc))

    def disconnect(self, user) -> ToolResult:
        from core.models import Integration
        deleted, _ = Integration.objects.filter(user=user, provider="google", name="calendar").delete()
        return ToolResult.ok(source=self.name, operation="disconnect", data={"disconnected": deleted > 0})

    def health_check(self, user) -> ToolResult:
        if self.mock_mode:
            return ToolResult.fail(
                source=self.name,
                operation="health_check",
                code=ErrorCode.NOT_SUPPORTED,
                message="NOT_CONFIGURED: credenciais do Google não configuradas.",
            )
        try:
            token = get_valid_access_token(user, "calendar")
        except NoValidTokenError as exc:
            return ToolResult.fail(source=self.name, operation="health_check", code=ErrorCode.INTEGRATION_UNAVAILABLE, message=str(exc))

        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if response.status_code == 200:
            return ToolResult.ok(source=self.name, operation="health_check", data={"status": "connected"})
        return self._map_error(response, "health_check")

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        if self.mock_mode:
            return self._execute_mock(operation, parameters)

        try:
            access_token = get_valid_access_token(user, "calendar")
        except NoValidTokenError as exc:
            return ToolResult.fail(
                source=self.name,
                operation=operation,
                code=ErrorCode.INTEGRATION_UNAVAILABLE,
                message=f"Google Calendar não conectado: {exc}. Acesse /oauth/google/start?whatsapp_number=SEU_NUMERO para autorizar.",
            )

        headers = {"Authorization": f"Bearer {access_token}"}

        if operation == "list":
            return self._list(headers, parameters)
        if operation == "get":
            return self._get(headers, parameters)
        if operation == "create":
            return self._create(headers, parameters)
        if operation == "update":
            return self._update(headers, parameters)
        if operation == "delete":
            return self._delete(headers, parameters)

        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.NOT_SUPPORTED,
            message=f"Operação '{operation}' não é suportada pelo CalendarAdapter.",
        )

    # ------------------------------------------------------------------
    # Operações reais
    # ------------------------------------------------------------------

    def _list(self, headers: dict, parameters: dict) -> ToolResult:
        time_min = parameters.get("time_min")
        time_max = parameters.get("time_max")
        if not time_min or not time_max:
            return ToolResult.fail(self.name, "list", ErrorCode.VALIDATION_ERROR, "'time_min' e 'time_max' são obrigatórios.")

        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary/events",
            headers=headers,
            params={
                "timeMin": time_min,
                "timeMax": time_max,
                "singleEvents": True,
                "orderBy": "startTime",
                "maxResults": 50,
            },
            timeout=15,
        )
        if response.status_code != 200:
            return self._map_error(response, "list")

        items = response.json().get("items", [])
        events = [self._normalize_event(e) for e in items]
        return ToolResult.ok(self.name, "list", data=events, metadata={"count": len(events)})

    def _get(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "get", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")

        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}",
            headers=headers,
            timeout=15,
        )
        if response.status_code != 200:
            return self._map_error(response, "get")
        return ToolResult.ok(self.name, "get", data=self._normalize_event(response.json()))

    def _create(self, headers: dict, parameters: dict) -> ToolResult:
        for field in ("summary", "start", "end"):
            if not parameters.get(field):
                return ToolResult.fail(self.name, "create", ErrorCode.VALIDATION_ERROR, f"'{field}' é obrigatório.")

        body = {
            "summary": parameters["summary"],
            "start": {"dateTime": parameters["start"], "timeZone": "America/Bahia"},
            "end": {"dateTime": parameters["end"], "timeZone": "America/Bahia"},
        }
        if parameters.get("description"):
            body["description"] = parameters["description"]
        if parameters.get("attendees"):
            body["attendees"] = [{"email": e} for e in parameters["attendees"]]

        response = requests.post(
            f"{CALENDAR_API_BASE}/calendars/primary/events",
            headers={**headers, "Content-Type": "application/json"},
            json=body,
            timeout=15,
        )
        if response.status_code not in (200, 201):
            return self._map_error(response, "create")
        return ToolResult.ok(self.name, "create", data=self._normalize_event(response.json()))

    def _update(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "update", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")

        patch = {}
        if parameters.get("summary"):
            patch["summary"] = parameters["summary"]
        if parameters.get("start"):
            patch["start"] = {"dateTime": parameters["start"], "timeZone": "America/Bahia"}
        if parameters.get("end"):
            patch["end"] = {"dateTime": parameters["end"], "timeZone": "America/Bahia"}
        if parameters.get("description"):
            patch["description"] = parameters["description"]

        response = requests.patch(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}",
            headers={**headers, "Content-Type": "application/json"},
            json=patch,
            timeout=15,
        )
        if response.status_code != 200:
            return self._map_error(response, "update")
        return ToolResult.ok(self.name, "update", data=self._normalize_event(response.json()))

    def _delete(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "delete", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")

        response = requests.delete(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}",
            headers=headers,
            timeout=15,
        )
        if response.status_code not in (200, 204):
            return self._map_error(response, "delete")
        return ToolResult.ok(self.name, "delete", data={"deleted": True, "event_id": event_id})

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_event(raw: dict) -> dict:
        start = raw.get("start", {})
        end = raw.get("end", {})
        return {
            "id": raw.get("id"),
            "summary": raw.get("summary", "(sem título)"),
            "description": raw.get("description", ""),
            "start": start.get("dateTime") or start.get("date"),
            "end": end.get("dateTime") or end.get("date"),
            "location": raw.get("location", ""),
            "attendees": [a.get("email") for a in raw.get("attendees", [])],
            "status": raw.get("status"),
            "html_link": raw.get("htmlLink", ""),
        }

    @staticmethod
    def _map_error(response: requests.Response, operation: str) -> ToolResult:
        status = response.status_code
        code = {
            401: ErrorCode.AUTH_ERROR,
            403: ErrorCode.PERMISSION_DENIED,
            404: ErrorCode.NOT_FOUND,
            429: ErrorCode.RATE_LIMIT,
        }.get(status, ErrorCode.EXTERNAL_SERVICE_ERROR if status >= 500 else ErrorCode.UNKNOWN_ERROR)
        logger.warning("calendar_api_error", extra={"tool": "calendar", "operation": operation, "status": status})
        return ToolResult.fail("calendar", operation, code, f"Google Calendar API retornou HTTP {status}: {response.text[:300]}")

    # ------------------------------------------------------------------
    # Mock mode (testes e instalações sem credenciais)
    # ------------------------------------------------------------------

    def _execute_mock(self, operation: str, parameters: dict) -> ToolResult:
        if operation == "list":
            return ToolResult.ok(
                source=self.name,
                operation="list",
                data=[],
                metadata={"note": "mock_mode ativo — Google Calendar não conectado", "count": 0},
            )
        return ToolResult.fail(
            source=self.name,
            operation=operation,
            code=ErrorCode.INTEGRATION_UNAVAILABLE,
            message="Google Calendar não está conectado. Acesse /oauth/google/start?whatsapp_number=SEU_NUMERO para autorizar.",
        )