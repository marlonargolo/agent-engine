"""Testes do CalendarAdapter em modo mock (§31, §32)."""
from integrations.base import ErrorCode
from integrations.calendar.adapter import CalendarAdapter


def test_mock_mode_active_without_credentials(settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = ""
    settings.GOOGLE_OAUTH_CLIENT_SECRET = ""
    adapter = CalendarAdapter()
    assert adapter.mock_mode is True


def test_health_check_reports_not_configured_honestly():
    adapter = CalendarAdapter(mock_mode=True)
    result = adapter.health_check(user=None)
    # Regra fundamental (§31): nunca fingir sucesso quando não está conectado.
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_list_in_mock_mode_returns_empty_never_fabricated_events():
    adapter = CalendarAdapter(mock_mode=True)
    result = adapter.execute(user=None, operation="list", parameters={})
    assert result.success is True
    assert result.data == []
    assert result.metadata["count"] == 0


def test_create_in_mock_mode_fails_instead_of_faking_success():
    adapter = CalendarAdapter(mock_mode=True)
    result = adapter.execute(user=None, operation="create", parameters={})
    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_capabilities_declare_correct_risk_levels():
    adapter = CalendarAdapter(mock_mode=True)
    caps = {c.name: c for c in adapter.capabilities()}
    assert caps["calendar.list"].requires_approval is False
    assert caps["calendar.create"].requires_approval is True
    assert caps["calendar.delete"].requires_approval is True
