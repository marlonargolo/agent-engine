"""
Testes do CalendarAdapter contra a API real do Google, com HTTP mockado
via `responses` (§22, §32 Fase 2 — mocks somente em testes).
"""
import datetime as dt

import pytest
import responses

from integrations.base import ErrorCode
from integrations.calendar.adapter import CalendarAdapter
from integrations.tests.factories import make_connected_user

pytestmark = pytest.mark.django_db


@responses.activate
def test_list_events_real_http_call():
    user = make_connected_user("google", "calendar")
    responses.add(
        responses.GET,
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        json={"items": [{"id": "evt1", "summary": "Reunião com João", "start": {"dateTime": "2026-08-12T15:00:00-03:00"}, "end": {"dateTime": "2026-08-12T16:00:00-03:00"}}]},
        status=200,
    )
    adapter = CalendarAdapter()
    result = adapter.execute(user, "list", {"time_min": "2026-08-12T00:00:00-03:00", "time_max": "2026-08-12T23:59:59-03:00"})

    assert result.success is True
    assert result.data[0]["summary"] == "Reunião com João"
    # valida que a chamada realmente incluiu o Bearer token
    assert responses.calls[0].request.headers["Authorization"] == "Bearer fake-access-token"


@responses.activate
def test_list_events_without_connection_fails_honestly():
    from core.models import User

    user = User.objects.create(whatsapp_number="5571988887777")
    adapter = CalendarAdapter()
    result = adapter.execute(user, "list", {"time_min": "x", "time_max": "y"})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE
    assert len(responses.calls) == 0  # nunca tenta chamar a API sem token


@responses.activate
def test_create_event_maps_401_to_auth_error():
    user = make_connected_user("google", "calendar")
    responses.add(
        responses.POST,
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        json={"error": {"message": "Invalid Credentials"}},
        status=401,
    )
    adapter = CalendarAdapter()
    result = adapter.execute(user, "create", {"summary": "X", "start": "2026-08-12T15:00:00-03:00", "end": "2026-08-12T16:00:00-03:00"})

    assert result.success is False
    assert result.error.code == ErrorCode.AUTH_ERROR


@responses.activate
def test_expired_token_triggers_real_refresh_call(settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = "client-id"
    settings.GOOGLE_OAUTH_CLIENT_SECRET = "client-secret"

    user = make_connected_user("google", "calendar")
    from core.models import Integration

    token = Integration.objects.get(user=user, provider="google", name="calendar").oauth_token
    token.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    token.save()

    responses.add(
        responses.POST,
        "https://oauth2.googleapis.com/token",
        json={"access_token": "new-access-token", "expires_in": 3600},
        status=200,
    )
    responses.add(
        responses.GET,
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        json={"items": []},
        status=200,
    )

    adapter = CalendarAdapter()
    result = adapter.execute(user, "list", {"time_min": "2026-08-12T00:00:00-03:00", "time_max": "2026-08-12T23:59:59-03:00"})

    assert result.success is True
    # segunda chamada (calendar) deve usar o token renovado
    assert responses.calls[1].request.headers["Authorization"] == "Bearer new-access-token"
