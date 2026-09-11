"""Testes do ClaudeProvider (§13, §31) — cliente Anthropic sempre mockado,
nunca chamando a API real."""
from integrations.base import ErrorCode
from integrations.claude_provider.adapter import ClaudeProvider


class _FakeTextBlock:
    type = "text"

    def __init__(self, text):
        self.text = text


class _FakeToolUseBlock:
    type = "tool_use"

    def __init__(self, id, name, input):  # noqa: A002 - espelha o SDK
        self.id = id
        self.name = name
        self.input = input


class _FakeResponse:
    def __init__(self, content, stop_reason="end_turn", id="msg_1", model="claude-sonnet-5"):  # noqa: A002
        self.content = content
        self.stop_reason = stop_reason
        self.id = id
        self.model = model


class _FakeMessages:
    def __init__(self, response=None, exception=None):
        self._response = response
        self._exception = exception
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        if self._exception:
            raise self._exception
        return self._response


class _FakeAnthropicClient:
    def __init__(self, response=None, exception=None):
        self.messages = _FakeMessages(response=response, exception=exception)


def test_not_configured_without_api_key(settings):
    settings.ANTHROPIC_API_KEY = ""
    provider = ClaudeProvider()
    result = provider.health_check(user=None)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_generate_parses_text_response(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    client = _FakeAnthropicClient(response=_FakeResponse([_FakeTextBlock("Olá! Tudo bem?")]))
    provider = ClaudeProvider(client=client)

    result = provider.execute(user=None, operation="generate", parameters={"messages": [{"role": "user", "content": "oi"}]})

    assert result.success is True
    assert result.data["stop_reason"] == "end_turn"
    assert result.data["content"] == [{"type": "text", "text": "Olá! Tudo bem?"}]


def test_generate_parses_tool_use_response(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    block = _FakeToolUseBlock(id="toolu_1", name="calendar__list", input={"time_min": "a", "time_max": "b"})
    client = _FakeAnthropicClient(response=_FakeResponse([block], stop_reason="tool_use"))
    provider = ClaudeProvider(client=client)

    result = provider.execute(user=None, operation="generate", parameters={"messages": []})

    assert result.success is True
    assert result.data["stop_reason"] == "tool_use"
    assert result.data["content"] == [
        {"type": "tool_use", "id": "toolu_1", "name": "calendar__list", "input": {"time_min": "a", "time_max": "b"}}
    ]


def test_generate_maps_api_failure_never_fakes_success(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    client = _FakeAnthropicClient(exception=RuntimeError("boom"))
    provider = ClaudeProvider(client=client)

    result = provider.execute(user=None, operation="generate", parameters={"messages": []})

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR


def test_generate_fails_honestly_when_not_configured(settings):
    settings.ANTHROPIC_API_KEY = ""
    provider = ClaudeProvider()

    result = provider.execute(user=None, operation="generate", parameters={"messages": []})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_unsupported_operation(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    provider = ClaudeProvider(client=_FakeAnthropicClient())

    result = provider.execute(user=None, operation="summarize", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_generate_passes_tools_to_client_when_present(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    client = _FakeAnthropicClient(response=_FakeResponse([_FakeTextBlock("ok")]))
    provider = ClaudeProvider(client=client)

    provider.execute(
        user=None,
        operation="generate",
        parameters={"messages": [], "tools": [{"name": "calendar__list", "description": "x", "input_schema": {}}]},
    )

    assert "tools" in client.messages.last_kwargs
    assert client.messages.last_kwargs["tools"][0]["name"] == "calendar__list"


def test_generate_includes_web_search_tool_by_default(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    settings.ANTHROPIC_WEB_SEARCH_ENABLED = True
    settings.ANTHROPIC_WEB_SEARCH_MAX_USES = 5
    client = _FakeAnthropicClient(response=_FakeResponse([_FakeTextBlock("ok")]))
    provider = ClaudeProvider(client=client)

    provider.execute(user=None, operation="generate", parameters={"messages": []})

    web_search_tools = [t for t in client.messages.last_kwargs["tools"] if t.get("name") == "web_search"]
    assert web_search_tools == [{"type": "web_search_20260209", "name": "web_search", "max_uses": 5}]


def test_generate_omits_web_search_tool_when_disabled(settings):
    settings.ANTHROPIC_API_KEY = "test-key"
    settings.ANTHROPIC_WEB_SEARCH_ENABLED = False
    client = _FakeAnthropicClient(response=_FakeResponse([_FakeTextBlock("ok")]))
    provider = ClaudeProvider(client=client)

    provider.execute(
        user=None,
        operation="generate",
        parameters={"messages": [], "tools": [{"name": "calendar__list", "description": "x", "input_schema": {}}]},
    )

    tool_names = [t.get("name") for t in client.messages.last_kwargs["tools"]]
    assert "web_search" not in tool_names


class _FakeServerToolResultBlock:
    type = "web_search_tool_result"

    def __init__(self, tool_use_id, content):
        self.tool_use_id = tool_use_id
        self.content = content

    def model_dump(self):
        return {"type": self.type, "tool_use_id": self.tool_use_id, "content": self.content}


def test_generate_preserves_full_payload_for_server_tool_blocks(settings):
    """web_search_tool_result (e outros blocos server-side) precisam ser
    ecoados de volta ao Claude com todos os campos — reduzir a {"type": ...}
    perderia dados obrigatórios e quebraria a próxima chamada em turnos com
    múltiplas tools (§13)."""
    settings.ANTHROPIC_API_KEY = "test-key"
    block = _FakeServerToolResultBlock(tool_use_id="srvtoolu_1", content=[{"type": "web_search_result", "url": "https://x"}])
    client = _FakeAnthropicClient(response=_FakeResponse([block]))
    provider = ClaudeProvider(client=client)

    result = provider.execute(user=None, operation="generate", parameters={"messages": []})

    assert result.data["content"] == [
        {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [{"type": "web_search_result", "url": "https://x"}]}
    ]
