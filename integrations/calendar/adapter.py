"""
CalendarAdapter — integração REAL com Google Calendar API v3 (§7 Fase 2).

Documentação oficial usada:
  https://developers.google.com/calendar/api/v3/reference/events

Nenhuma operação aqui retorna dado inventado. Se a integração não estiver
conectada, `execute()` retorna ToolResult.fail(NOT_FOUND/INTEGRATION_UNAVAILABLE)
— nunca uma lista vazia disfarçada de "sem eventos".
"""
from __future__ import annotations

import logging

import requests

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

    def capabilities(self) -> list[ToolCapability]:
        return [
            ToolCapability(
                name="calendar.list",
                description="Lista eventos do Google Calendar em um intervalo de datas ISO 8601.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "time_min": {"type": "string", "description": "ISO 8601, ex: 2026-08-12T00:00:00-03:00"},
                        "time_max": {"type": "string", "description": "ISO 8601"},
                    },
                    "required": ["time_min", "time_max"],
                },
            ),
            ToolCapability(
                name="calendar.get",
                description="Recupera um evento específico pelo ID.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
                required_scope="https://www.googleapis.com/auth/calendar",
                parameters_schema={"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]},
            ),
            ToolCapability(
                name="calendar.create",
                description="Cria um novo evento no calendário primário.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string"},
                        "start": {"type": "string", "description": "ISO 8601"},
                        "end": {"type": "string", "description": "ISO 8601"},
                        "attendees": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["summary", "start", "end"],
                },
            ),
            ToolCapability(
                name="calendar.update",
                description="Atualiza um evento existente.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar",
                parameters_schema={"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]},
            ),
            ToolCapability(
                name="calendar.delete",
                description="Exclui um evento existente.",
                risk_level=RiskLevel.EXECUTION,
                requires_approval=True,
                required_scope="https://www.googleapis.com/auth/calendar",
                parameters_schema={"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]},
            ),
        ]

    def connect(self, user) -> ToolResult:
        # A conexão de fato acontece pelo fluxo OAuth (ver integrations/google_oauth/views.py).
        # Este método existe para satisfazer o contrato IntegrationAdapter e é usado
        # apenas para checagens programáticas de estado.
        try:
            get_valid_access_token(user, "calendar")
            return ToolResult.ok(self.name, "connect", data={"connected": True})
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, "connect", ErrorCode.AUTH_ERROR, str(exc))

    def disconnect(self, user) -> ToolResult:
        from core.models import Integration

        deleted, _ = Integration.objects.filter(user=user, provider="google", name="calendar").delete()
        return ToolResult.ok(self.name, "disconnect", data={"disconnected": deleted > 0})

    def health_check(self, user) -> ToolResult:
        try:
            token = get_valid_access_token(user, "calendar")
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, "health_check", ErrorCode.INTEGRATION_UNAVAILABLE, str(exc))

        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if response.status_code == 200:
            return ToolResult.ok(self.name, "health_check", data={"status": "connected"})
        return self._map_error_response(response, "health_check")

    def execute(self, user, operation: str, parameters: dict) -> ToolResult:
        try:
            access_token = get_valid_access_token(user, "calendar")
        except NoValidTokenError as exc:
            return ToolResult.fail(self.name, operation, ErrorCode.INTEGRATION_UNAVAILABLE, str(exc))

        headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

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
            self.name, operation, ErrorCode.NOT_SUPPORTED,
            f"Operação '{operation}' não é suportada pelo CalendarAdapter.",
        )

    # ------------------------------------------------------------------
    def _list(self, headers: dict, parameters: dict) -> ToolResult:
        time_min = parameters.get("time_min")
        time_max = parameters.get("time_max")
        if not time_min or not time_max:
            return ToolResult.fail(
                self.name, "list", ErrorCode.VALIDATION_ERROR,
                "Parâmetros 'time_min' e 'time_max' (ISO 8601) são obrigatórios.",
            )
        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary/events",
            headers=headers,
            params={
                "timeMin": time_min,
                "timeMax": time_max,
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": 50,
            },
            timeout=15,
        )
        if response.status_code != 200:
            return self._map_error_response(response, "list")

        raw_events = response.json().get("items", [])
        events = [self._normalize_event(e) for e in raw_events]
        return ToolResult.ok(self.name, "list", data=events, metadata={"count": len(events)})

    def _get(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "get", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")
        response = requests.get(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}", headers=headers, timeout=15
        )
        if response.status_code != 200:
            return self._map_error_response(response, "get")
        return ToolResult.ok(self.name, "get", data=self._normalize_event(response.json()))

    def _create(self, headers: dict, parameters: dict) -> ToolResult:
        for field in ("summary", "start", "end"):
            if not parameters.get(field):
                return ToolResult.fail(self.name, "create", ErrorCode.VALIDATION_ERROR, f"'{field}' é obrigatório.")

        body = {
            "summary": parameters["summary"],
            "start": {"dateTime": parameters["start"]},
            "end": {"dateTime": parameters["end"]},
        }
        if parameters.get("attendees"):
            body["attendees"] = [{"email": e} for e in parameters["attendees"]]
        if parameters.get("description"):
            body["description"] = parameters["description"]

        response = requests.post(
            f"{CALENDAR_API_BASE}/calendars/primary/events", headers=headers, json=body, timeout=15
        )
        if response.status_code not in (200, 201):
            return self._map_error_response(response, "create")
        return ToolResult.ok(self.name, "create", data=self._normalize_event(response.json()))

    def _update(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "update", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")
        body = {}
        if parameters.get("summary"):
            body["summary"] = parameters["summary"]
        if parameters.get("start"):
            body["start"] = {"dateTime": parameters["start"]}
        if parameters.get("end"):
            body["end"] = {"dateTime": parameters["end"]}
        response = requests.patch(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}", headers=headers, json=body, timeout=15
        )
        if response.status_code != 200:
            return self._map_error_response(response, "update")
        return ToolResult.ok(self.name, "update", data=self._normalize_event(response.json()))

    def _delete(self, headers: dict, parameters: dict) -> ToolResult:
        event_id = parameters.get("event_id")
        if not event_id:
            return ToolResult.fail(self.name, "delete", ErrorCode.VALIDATION_ERROR, "'event_id' é obrigatório.")
        response = requests.delete(
            f"{CALENDAR_API_BASE}/calendars/primary/events/{event_id}", headers=headers, timeout=15
        )
        if response.status_code not in (200, 204):
            return self._map_error_response(response, "delete")
        return ToolResult.ok(self.name, "delete", data={"event_id": event_id, "deleted": True})

    @staticmethod
    def _normalize_event(raw: dict) -> dict:
        return {
            "id": raw.get("id"),
            "summary": raw.get("summary", "(sem título)"),
            "start": raw.get("start", {}).get("dateTime") or raw.get("start", {}).get("date"),
            "end": raw.get("end", {}).get("dateTime") or raw.get("end", {}).get("date"),
            "attendees": [a.get("email") for a in raw.get("attendees", [])],
            "html_link": raw.get("htmlLink"),
            "status": raw.get("status"),
        }

    @staticmethod
    def _map_error_response(response: requests.Response, operation: str) -> ToolResult:
        status = response.status_code
        if status == 401:
            code = ErrorCode.AUTH_ERROR
        elif status == 403:
            code = ErrorCode.PERMISSION_DENIED
        elif status == 404:
            code = ErrorCode.NOT_FOUND
        elif status == 429:
            code = ErrorCode.RATE_LIMIT
        elif status >= 500:
            code = ErrorCode.EXTERNAL_SERVICE_ERROR
        else:
            code = ErrorCode.UNKNOWN_ERROR
        message = f"Google Calendar API retornou HTTP {status}: {response.text[:300]}"
        logger.warning("calendar_api_error", extra={"tool": "calendar", "operation": operation, "status": status})
        return ToolResult.fail("calendar", operation, code, message)
