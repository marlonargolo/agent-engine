"""Testes do SlackAdapter contra a API real, com HTTP mockado."""
import pytest
import responses

from integrations.base import ErrorCode
from integrations.slack.adapter import SlackAdapter
from integrations.tests.factories import make_connected_user

pytestmark = pytest.mark.django_db


@responses.activate
def test_search_returns_normalized_matches():
    user = make_connected_user("slack", "slack")
    responses.add(
        responses.GET,
        "https://slack.com/api/search.messages",
        json={"ok": True, "messages": {"matches": [{"text": "falamos do projeto X", "user": "U1", "ts": "123.456", "channel": {"name": "geral"}, "permalink": "https://slack.com/x"}]}},
        status=200,
    )
    adapter = SlackAdapter()
    result = adapter.execute(user, "search", {"query": "projeto X"})

    assert result.success is True
    assert result.data[0]["text"] == "falamos do projeto X"


@responses.activate
def test_missing_scope_maps_to_permission_denied():
    user = make_connected_user("slack", "slack")
    responses.add(responses.GET, "https://slack.com/api/search.messages", json={"ok": False, "error": "missing_scope"}, status=200)
    adapter = SlackAdapter()
    result = adapter.execute(user, "search", {"query": "x"})
    assert result.success is False
    assert result.error.code == ErrorCode.PERMISSION_DENIED


@responses.activate
def test_send_requires_channel_and_text():
    user = make_connected_user("slack", "slack")
    adapter = SlackAdapter()
    result = adapter.execute(user, "send", {"channel_id": "C1"})
    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_execute_without_connection_never_fakes_success():
    from core.models import User

    user = User.objects.create(whatsapp_number="5571977776666")
    adapter = SlackAdapter()
    result = adapter.execute(user, "search", {"query": "x"})
    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE
