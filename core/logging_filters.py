"""
Logging estruturado com redação automática de secrets (§33, §34).

Regra fundamental: NUNCA logar access_token, refresh_token, client_secret,
API keys ou senhas — mesmo acidentalmente, dentro de mensagens de erro
de terceiros que podem conter esses valores.
"""
import json
import logging
import re
import time

_SECRET_KEY_PATTERNS = re.compile(
    r"(access_token|refresh_token|client_secret|api[_-]?key|password|senha|"
    r"authorization|bearer)",
    re.IGNORECASE,
)

# Redige valores que "parecem" tokens longos (heurística de segurança extra,
# além da redação por nome de campo).
_LOOKS_LIKE_TOKEN = re.compile(r"[A-Za-z0-9_\-]{24,}")


def redact(value: str) -> str:
    if not isinstance(value, str):
        return value
    return _LOOKS_LIKE_TOKEN.sub("[REDACTED]", value)


def redact_mapping(data: dict) -> dict:
    """Redige recursivamente qualquer chave que pareça um secret."""
    if not isinstance(data, dict):
        return data
    cleaned = {}
    for key, value in data.items():
        if _SECRET_KEY_PATTERNS.search(str(key)):
            cleaned[key] = "[REDACTED]"
        elif isinstance(value, dict):
            cleaned[key] = redact_mapping(value)
        elif isinstance(value, str):
            cleaned[key] = redact(value)
        else:
            cleaned[key] = value
    return cleaned


class RedactSecretsFilter(logging.Filter):
    """Aplica redação à mensagem final antes dela sair pelo handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(str(record.getMessage()))
            record.args = ()
        except Exception:
            # Nunca deixar o logging quebrar a aplicação.
            pass
        return True


class StructuredFormatter(logging.Formatter):
    """Formata registros como JSON de uma linha (facilita ingestão por
    ferramentas de observabilidade externas — §33)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in (
            "request_id",
            "conversation_id",
            "user_id",
            "intent",
            "tool",
            "operation",
            "duration",
            "status",
        ):
            if hasattr(record, attr):
                payload[attr] = getattr(record, attr)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)
