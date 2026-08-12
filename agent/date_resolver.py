"""
DateResolver — converte expressões relativas em datas absolutas (§11 Fase 2,
§19 Fase 1). Implementação determinística, sem dependência de NLP pesada,
cobrindo os casos exigidos pela especificação.

Sempre considera o timezone do usuário (ou o default do sistema).
"""
from __future__ import annotations

import datetime as dt
import re
import zoneinfo

_WEEKDAYS_PT = {
    "segunda": 0, "segunda-feira": 0,
    "terca": 1, "terça": 1, "terca-feira": 1, "terça-feira": 1,
    "quarta": 2, "quarta-feira": 2,
    "quinta": 3, "quinta-feira": 3,
    "sexta": 4, "sexta-feira": 4,
    "sabado": 5, "sábado": 5,
    "domingo": 6,
}


class DateResolutionError(Exception):
    pass


def _tz(timezone_name: str) -> zoneinfo.ZoneInfo:
    try:
        return zoneinfo.ZoneInfo(timezone_name)
    except Exception as exc:
        raise DateResolutionError(f"Timezone inválido: '{timezone_name}'") from exc


def now(timezone_name: str) -> dt.datetime:
    return dt.datetime.now(_tz(timezone_name))


def resolve_day_range(expression: str, timezone_name: str) -> tuple[dt.datetime, dt.datetime]:
    """
    Resolve uma expressão relativa de UM dia (ex.: 'amanhã', 'sexta-feira')
    para o intervalo [00:00, 23:59:59] daquele dia, no timezone do usuário.

    Levanta DateResolutionError se a expressão não for reconhecida — o
    Agent Engine deve então perguntar ao usuário em vez de adivinhar (§35).
    """
    tzinfo = _tz(timezone_name)
    today = dt.datetime.now(tzinfo).date()
    expr = expression.strip().lower()
    expr = re.sub(r"\s+", " ", expr)

    target_date: dt.date | None = None

    if expr in ("hoje",):
        target_date = today
    elif expr in ("amanha", "amanhã"):
        target_date = today + dt.timedelta(days=1)
    elif expr in ("depois de amanha", "depois de amanhã"):
        target_date = today + dt.timedelta(days=2)
    elif expr in ("ontem",):
        target_date = today - dt.timedelta(days=1)
    else:
        match_daqui = re.match(r"daqui a (\d+) dias?", expr)
        if match_daqui:
            target_date = today + dt.timedelta(days=int(match_daqui.group(1)))
        else:
            expr_clean = expr.replace("próxima ", "").replace("proxima ", "").replace("próximo ", "").replace("proximo ", "")
            if expr_clean in _WEEKDAYS_PT:
                target_weekday = _WEEKDAYS_PT[expr_clean]
                days_ahead = (target_weekday - today.weekday()) % 7
                is_next = expr.startswith(("próxima", "proxima", "próximo", "proximo"))
                if days_ahead == 0 and is_next:
                    days_ahead = 7
                elif days_ahead == 0:
                    days_ahead = 0  # hoje é o dia da semana citado
                target_date = today + dt.timedelta(days=days_ahead)

    if target_date is None:
        raise DateResolutionError(f"Não foi possível resolver a expressão de data: '{expression}'")

    start = dt.datetime.combine(target_date, dt.time.min, tzinfo=tzinfo)
    end = dt.datetime.combine(target_date, dt.time.max.replace(microsecond=0), tzinfo=tzinfo)
    return start, end


def resolve_week_range(expression: str, timezone_name: str) -> tuple[dt.datetime, dt.datetime]:
    """Resolve 'esta semana' / 'semana que vem' para [segunda 00:00, domingo 23:59]."""
    tzinfo = _tz(timezone_name)
    today = dt.datetime.now(tzinfo).date()
    expr = expression.strip().lower()

    monday = today - dt.timedelta(days=today.weekday())
    if "que vem" in expr or "próxima semana" in expr or "proxima semana" in expr:
        monday += dt.timedelta(days=7)
    elif "esta semana" not in expr and "essa semana" not in expr:
        raise DateResolutionError(f"Não foi possível resolver a expressão de semana: '{expression}'")

    sunday = monday + dt.timedelta(days=6)
    start = dt.datetime.combine(monday, dt.time.min, tzinfo=tzinfo)
    end = dt.datetime.combine(sunday, dt.time.max.replace(microsecond=0), tzinfo=tzinfo)
    return start, end
