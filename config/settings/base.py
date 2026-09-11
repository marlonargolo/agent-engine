"""
Settings base — compartilhado entre development, testing e production.

Regra de segurança (§29, §34 da especificação):
Nenhum secret é definido diretamente aqui. Tudo vem de variáveis de ambiente.
"""
import os
from pathlib import Path
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Carrega .env apenas se existir (produção deve usar secret manager real, ver SECURITY.md)
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "insecure-dev-key-change-me")

DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"

ALLOWED_HOSTS = [h.strip() for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "rest_framework",
    # apps internos do agente
    "core",
    "agent",
    "integrations",
    "memory",
    "scheduler",
    "events",
    "tasks",
    "audit",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "pt-br"

# Fuso horário padrão do agente (§19 — resolução de datas relativas).
# Pode ser sobrescrito por usuário futuramente via UserPreferences.
TIME_ZONE = os.getenv("AGENT_DEFAULT_TIMEZONE", "America/Bahia")
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Banco de dados (PostgreSQL — §24, §33)
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "agente_pessoal"),
        "USER": os.getenv("POSTGRES_USER", "agente_pessoal"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
        "HOST": os.getenv("POSTGRES_HOST", "localhost"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

# ---------------------------------------------------------------------------
# Redis / Celery (§20 Scheduler, §33)
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True

# ---------------------------------------------------------------------------
# Logging estruturado (§33 — Observabilidade)
# Nunca logar secrets: ver core.logging_filters.RedactSecretsFilter
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "redact_secrets": {
            "()": "core.logging_filters.RedactSecretsFilter",
        },
    },
    "formatters": {
        "structured": {
            "()": "core.logging_filters.StructuredFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "structured",
            "filters": ["redact_secrets"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("LOG_LEVEL", "INFO"),
    },
    "loggers": {
        "agent": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO"), "propagate": False},
        "integrations": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO"), "propagate": False},
        "audit": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}

# ---------------------------------------------------------------------------
# Chaves de integração — nunca hardcoded (§29, §34)
# Apenas referências de configuração; credenciais de usuário ficam em
# core.CredentialReference, nunca em texto puro no banco de negócio.
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5")
# Pesquisa na internet (§7) — tool nativa `web_search` da Messages API do
# Claude (server-side, sem credencial adicional). MAX_USES limita quantas
# buscas o modelo pode fazer em um único turno, por custo.
ANTHROPIC_WEB_SEARCH_ENABLED = os.getenv("ANTHROPIC_WEB_SEARCH_ENABLED", "true").lower() == "true"
ANTHROPIC_WEB_SEARCH_MAX_USES = int(os.getenv("ANTHROPIC_WEB_SEARCH_MAX_USES", "5"))

WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_BUSINESS_ACCOUNT_ID = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
# Usado para validar a assinatura X-Hub-Signature-256 do webhook (App Secret
# do app Meta, não confundir com o token de acesso). Ver §37 (segurança).
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v21.0")
WHATSAPP_GRAPH_BASE_URL = os.getenv("WHATSAPP_GRAPH_BASE_URL", "https://graph.facebook.com")

GOOGLE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "")
GOOGLE_OAUTH_REDIRECT_URI = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "")

# Token de sistema (Business Manager) desta instalação — usado tanto para o
# fallback global (single-tenant) quanto para clientes que compartilharam a
# própria conta de anúncios com o nosso Business Manager (ver FACEBOOK_ADS.md).
FACEBOOK_ADS_ACCESS_TOKEN = os.getenv("FACEBOOK_ADS_ACCESS_TOKEN", "")
FACEBOOK_ADS_AD_ACCOUNT_ID = os.getenv("FACEBOOK_ADS_AD_ACCOUNT_ID", "")
FACEBOOK_ADS_API_VERSION = os.getenv("FACEBOOK_ADS_API_VERSION", "v21.0")
FACEBOOK_GRAPH_BASE_URL = os.getenv("FACEBOOK_GRAPH_BASE_URL", "https://graph.facebook.com")

# Login do Facebook (OAuth) — alternativa por usuário ao compartilhamento via
# Business Manager acima; cada cliente conecta a própria conta diretamente.
FACEBOOK_OAUTH_CLIENT_ID = os.getenv("FACEBOOK_OAUTH_CLIENT_ID", "")
FACEBOOK_OAUTH_CLIENT_SECRET = os.getenv("FACEBOOK_OAUTH_CLIENT_SECRET", "")
FACEBOOK_OAUTH_REDIRECT_URI = os.getenv("FACEBOOK_OAUTH_REDIRECT_URI", "")

SLACK_CLIENT_ID = os.getenv("SLACK_CLIENT_ID", "")
SLACK_CLIENT_SECRET = os.getenv("SLACK_CLIENT_SECRET", "")
SLACK_SIGNING_SECRET = os.getenv("SLACK_SIGNING_SECRET", "")
SLACK_OAUTH_REDIRECT_URI = os.getenv("SLACK_OAUTH_REDIRECT_URI", "")

LOVABLE_API_KEY = os.getenv("LOVABLE_API_KEY", "")

# OpenAI — usado apenas para transcrição de áudio (Whisper) das mensagens de
# voz recebidas pelo WhatsApp, já que a Messages API do Claude não aceita
# áudio como entrada (ver integrations/audio_transcription).
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_TRANSCRIPTION_MODEL = os.getenv("OPENAI_TRANSCRIPTION_MODEL", "whisper-1")
# Geração de imagens (§7) — quando o usuário pede para criar/gerar uma
# imagem, o Claude aciona esta ferramenta e a OpenAI assume a tarefa.
OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1")


CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}