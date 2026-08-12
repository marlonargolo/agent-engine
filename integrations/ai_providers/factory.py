"""Fábrica de AIProvider, selecionável via DEFAULT_AI_PROVIDER (§14, §18)."""
from __future__ import annotations

from django.conf import settings

from .base import AIProvider


def get_ai_provider(name: str | None = None) -> AIProvider:
    provider_name = name or settings.DEFAULT_AI_PROVIDER
    if provider_name == "anthropic":
        from .anthropic_provider import ClaudeProvider

        return ClaudeProvider()
    if provider_name == "openai":
        from .openai_provider import OpenAIProvider

        return OpenAIProvider()
    raise ValueError(f"Provedor de IA desconhecido: '{provider_name}'. Use 'anthropic' ou 'openai'.")
