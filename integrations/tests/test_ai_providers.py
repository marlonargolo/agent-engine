"""
Testes dos AI Providers reais (Anthropic e OpenAI).

Os SDKs oficiais usam httpx internamente (não `requests`), então mockamos
no nível do método do SDK (`client.messages.create` / `client.chat.completions.create`)
em vez do transporte HTTP bruto — é o padrão recomendado pelos próprios
SDKs para testes, e ainda assim exercita 100% do código de parsing e
construção de request que roda em produção (§22 Fase 2).
"""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from integrations.ai_providers.anthropic_provider import ClaudeProvider
from integrations.ai_providers.openai_provider import OpenAIProvider


def test_claude_provider_parses_tool_use_block(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    settings.ANTHROPIC_MODEL = "claude-sonnet-4-6"

    tool_use_block = SimpleNamespace(type="tool_use", id="toolu_1", name="calendar.list", input={"time_min": "a", "time_max": "b"})
    fake_response = MagicMock()
    fake_response.content = [tool_use_block]
    fake_response.model_dump.return_value = {"id": "msg_1", "content": [{"type": "tool_use"}]}

    captured_kwargs = {}

    def fake_create(**kwargs):
        captured_kwargs.update(kwargs)
        return fake_response

    provider = ClaudeProvider()
    monkeypatch.setattr(provider._client.messages, "create", fake_create)

    response = provider.generate(
        system_prompt="sistema",
        messages=[{"role": "user", "content": "o que tenho amanhã?"}],
        tools=[{"name": "calendar.list", "description": "lista eventos", "parameters": {"type": "object", "properties": {}}}],
    )

    assert response.text is None
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].tool_name == "calendar.list"
    assert response.tool_calls[0].arguments == {"time_min": "a", "time_max": "b"}

    # valida que a chamada real ao SDK foi montada no formato correto da Anthropic
    assert captured_kwargs["tools"][0]["name"] == "calendar.list"
    assert "input_schema" in captured_kwargs["tools"][0]
    assert captured_kwargs["model"] == "claude-sonnet-4-6"


def test_claude_provider_parses_final_text_response(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    settings.ANTHROPIC_MODEL = "claude-sonnet-4-6"

    text_block = SimpleNamespace(type="text", text="Você não tem compromissos amanhã.")
    fake_response = MagicMock()
    fake_response.content = [text_block]
    fake_response.model_dump.return_value = {"id": "msg_2"}

    provider = ClaudeProvider()
    monkeypatch.setattr(provider._client.messages, "create", lambda **kwargs: fake_response)

    response = provider.generate(system_prompt="sistema", messages=[{"role": "user", "content": "e aí?"}])
    assert response.tool_calls == []
    assert "não tem compromissos" in response.text


def test_openai_provider_parses_tool_call(settings, monkeypatch):
    settings.OPENAI_API_KEY = "sk-test"
    settings.OPENAI_MODEL = "gpt-4o"

    tool_call = SimpleNamespace(
        id="call_1", type="function",
        function=SimpleNamespace(name="gmail.search", arguments=json.dumps({"query": "from:joao"})),
    )
    message = MagicMock()
    message.content = None
    message.tool_calls = [tool_call]
    message.model_dump.return_value = {"role": "assistant", "tool_calls": [{"id": "call_1"}]}
    choice = SimpleNamespace(message=message, finish_reason="tool_calls")
    fake_response = MagicMock()
    fake_response.choices = [choice]
    fake_response.model_dump.return_value = {"id": "chatcmpl_1"}

    captured_kwargs = {}

    def fake_create(**kwargs):
        captured_kwargs.update(kwargs)
        return fake_response

    provider = OpenAIProvider()
    monkeypatch.setattr(provider._client.chat.completions, "create", fake_create)

    response = provider.generate(
        system_prompt="sistema",
        messages=[{"role": "user", "content": "procure e-mails do joão"}],
        tools=[{"name": "gmail.search", "description": "busca e-mails", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}],
    )

    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].tool_name == "gmail.search"
    assert response.tool_calls[0].arguments == {"query": "from:joao"}
    assert captured_kwargs["tools"][0]["function"]["name"] == "gmail.search"
    assert captured_kwargs["model"] == "gpt-4o"


def test_factory_raises_clear_error_for_unknown_provider(settings):
    from integrations.ai_providers.factory import get_ai_provider

    settings.ANTHROPIC_API_KEY = "x"
    with pytest.raises(ValueError):
        get_ai_provider("nonexistent")
