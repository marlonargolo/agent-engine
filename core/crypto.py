"""
Criptografia de credenciais em repouso (§28 da Fase 2, §34 da Fase 1).

Usa Fernet (AES-128-CBC + HMAC) simétrico. A chave vem exclusivamente de
variável de ambiente (`TOKEN_ENCRYPTION_KEY`) — nunca do código.

Em produção real, o recomendado é usar um Secret Manager gerenciado
(GCP Secret Manager, AWS KMS, Vault) para a CHAVE em si. Esta camada aqui
cobre o requisito mínimo: nenhum token OAuth fica em texto puro no banco.
"""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken
from django.core.exceptions import ImproperlyConfigured


def _get_fernet() -> Fernet:
    key = os.getenv("TOKEN_ENCRYPTION_KEY", "")
    if not key:
        raise ImproperlyConfigured(
            "TOKEN_ENCRYPTION_KEY não configurada. Gere uma com "
            "`python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"` "
            "e defina no .env. Sem essa chave, tokens OAuth não podem ser "
            "armazenados nem lidos com segurança."
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(plain_text: str) -> str:
    if plain_text is None:
        return ""
    return _get_fernet().encrypt(plain_text.encode()).decode()


def decrypt(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    try:
        return _get_fernet().decrypt(cipher_text.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Não foi possível descriptografar o token — chave incorreta ou dado corrompido.") from exc
