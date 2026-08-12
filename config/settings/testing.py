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

import os as _os  # noqa: E402

# Chave de teste determinística — NUNCA usar em produção (ver SECURITY.md).
_os.environ.setdefault("TOKEN_ENCRYPTION_KEY", "Jg-JqEAZWjiC4BUQUbPHd-VmG-R2AtDwg5qbATptUis=")
