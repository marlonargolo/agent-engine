"""Testes do DateResolver (§11 Fase 2, §19 Fase 1)."""
import datetime as dt

import pytest

from agent.date_resolver import DateResolutionError, resolve_day_range, resolve_week_range

TZ = "America/Bahia"


def test_resolve_hoje():
    start, end = resolve_day_range("hoje", TZ)
    today = dt.datetime.now(start.tzinfo).date()
    assert start.date() == today
    assert end.date() == today


def test_resolve_amanha():
    start, _ = resolve_day_range("amanhã", TZ)
    tomorrow = (dt.datetime.now(start.tzinfo) + dt.timedelta(days=1)).date()
    assert start.date() == tomorrow


def test_resolve_depois_de_amanha():
    start, _ = resolve_day_range("depois de amanhã", TZ)
    expected = (dt.datetime.now(start.tzinfo) + dt.timedelta(days=2)).date()
    assert start.date() == expected


def test_resolve_daqui_a_n_dias():
    start, _ = resolve_day_range("daqui a 3 dias", TZ)
    expected = (dt.datetime.now(start.tzinfo) + dt.timedelta(days=3)).date()
    assert start.date() == expected


def test_resolve_dia_da_semana():
    start, _ = resolve_day_range("sexta-feira", TZ)
    assert start.weekday() == 4  # sexta


def test_resolve_semana_que_vem():
    start, end = resolve_week_range("semana que vem", TZ)
    assert start.weekday() == 0  # segunda
    assert end.weekday() == 6  # domingo
    assert (end.date() - start.date()).days == 6


def test_unrecognized_expression_raises_instead_of_guessing():
    with pytest.raises(DateResolutionError):
        resolve_day_range("depois do carnaval", TZ)


def test_range_respects_timezone():
    start, _ = resolve_day_range("hoje", "America/Bahia")
    assert str(start.tzinfo) == "America/Bahia"
