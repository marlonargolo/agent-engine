"""Testes do GmailAdapter contra a API real, com HTTP mockado."""
import pytest
import responses

from integrations.base import ErrorCode
from integrations.gmail.adapter import GmailAdapter
from integrations.tests.factories import make_connected_user

pytestmark = pytest.mark.django_db


@responses.activate
def test_search_lists_then_fetches_each_message_metadata():
    user = make_connected_user("google", "gmail")
    responses.add(
        responses.GET,
        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
        json={"messages": [{"id": "m1"}, {"id": "m2"}]},
        status=200,
    )
    responses.add(
        responses.GET,
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/m1",
        json={"id": "m1", "threadId": "t1", "snippet": "oi", "payload": {"headers": [{"name": "Subject", "value": "Assunto 1"}, {"name": "From", "value": "joao@example.com"}]}},
        status=200,
    )
    responses.add(
        responses.GET,
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/m2",
        json={"id": "m2", "threadId": "t2", "snippet": "oi2", "payload": {"headers": [{"name": "Subject", "value": "Assunto 2"}, {"name": "From", "value": "maria@example.com"}]}},
        status=200,
    )

    adapter = GmailAdapter()
    result = adapter.execute(user, "search", {"query": "from:joao"})

    assert result.success is True
    assert len(result.data) == 2
    assert result.data[0]["subject"] == "Assunto 1"


@responses.activate
def test_send_builds_valid_mime_and_calls_send_endpoint():
    user = make_connected_user("google", "gmail")
    responses.add(
        responses.POST,
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        json={"id": "sent1"},
        status=200,
    )
    adapter = GmailAdapter()
    result = adapter.execute(user, "send", {"to": "joao@example.com", "subject": "Oi", "body": "Podemos conversar amanhã."})

    assert result.success is True
    assert result.data["message_id"] == "sent1"


@responses.activate
def test_gmail_404_maps_to_not_found():
    user = make_connected_user("google", "gmail")
    responses.add(
        responses.GET,
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/unknown",
        json={"error": {"message": "not found"}},
        status=404,
    )
    adapter = GmailAdapter()
    result = adapter.execute(user, "get", {"message_id": "unknown"})
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_FOUND
