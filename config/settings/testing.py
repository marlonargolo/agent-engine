from .base import *  # noqa

DEBUG = False

# Testes unitários/integração não devem depender de um Postgres real
# rodando (isso é coberto separadamente por testes de integração com
# docker-compose, ver TESTING.md). Para a suíte padrão, SQLite em memória
# é suficiente e mais rápido.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
