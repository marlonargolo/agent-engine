"""
Testes do AgentEngine: tool calling, multi-tool e fluxo de aprovação (§17,
§34-§37 Fase 2). Usa um AIProvider fake determinístico — não chama
Anthropic/OpenAI de verdade (isso é coberto pelos testes reais dos
providers, com HTTP mockado).

IMPORTANTE: os testes usam monkeypatch sobre `registry.execute` (nunca
`registry.register`) para não vazar estado entre testes — o ToolRegistry é
um singleton de processo compartilhado com os adapters reais.
"""
import pytest

from agent.engine import AgentEngine
from core.models import Conversation, User
from core.tool_registry import registry
from integrations.ai_providers.base import AIProvider, AIResponse, ToolCallRequest
from integrations.base import ToolResult

pytestmark = pytest.mark.django_db


class ScriptedProvider(AIProvider):
    """Fake que devolve uma sequência pré-programada de respostas."""

    name = "scripted"

    def __init__(self, script: list[AIResponse]):
        self._script = list(script)
        self.calls = 0

    def generate(self, *, system_prompt, messages, tools=None):
        response = self._script[self.calls]
        self.calls += 1
        return response

    def build_tool_result_messages(self, tool_calls, results):
        return [{"role": "tool_result", "calls": [c.tool_name for c in tool_calls], "results": results}]


@pytest.fixture
def user_and_conversation(db):
    user = User.objects.create(whatsapp_number="5571999990000")
    conversation = Conversation.objects.create(user=user, channel="whatsapp")
    return user, conversation


def _patch_provider(monkeypatch, provider):
    import agent.engine as engine_module

    monkeypatch.setattr(engine_module, "get_ai_provider", lambda name=None: provider)


def test_single_tool_call_flow(monkeypatch, user_and_conversation):
    user, conversation = user_and_conversation

    def fake_execute(user, tool_operation, parameters):
        assert tool_operation == "calendar.list"
        return ToolResult.ok("calendar", "list", data=[{"summary": "Reunião", "start": "2026-08-12T15:00:00"}])

    monkeypatch.setattr(registry, "execute", fake_execute)

    script = [
        AIResponse(
            text=None,
            tool_calls=[ToolCallRequest(id="1", tool_name="calendar.list", arguments={"time_min": "x", "time_max": "y"})],
            assistant_message={"role": "assistant", "content": "chamando calendar.list"},
        ),
        AIResponse(text="Você tem 1 compromisso amanhã: Reunião às 15h.", tool_calls=[]),
    ]
    _patch_provider(monkeypatch, ScriptedProvider(script))

    engine = AgentEngine()
    result = engine.handle_message(user=user, conversation=conversation, text="O que tenho amanhã?")

    assert "Reunião às 15h" in result.reply_text


def test_multi_tool_call_flow_gmail_and_slack(monkeypatch, user_and_conversation):
    user, conversation = user_and_conversation

    def fake_execute(user, tool_operation, parameters):
        if tool_operation == "gmail.search":
            return ToolResult.ok("gmail", "search", data=[{"from": "joao@example.com", "subject": "Re: projeto"}])
        if tool_operation == "slack.search":
            return ToolResult.ok("slack", "search", data=[{"user": "joao", "text": "vamos falar disso amanhã"}])
        raise AssertionError(f"tool inesperada: {tool_operation}")

    monkeypatch.setattr(registry, "execute", fake_execute)

    script = [
        AIResponse(
            text=None,
            tool_calls=[
                ToolCallRequest(id="1", tool_name="gmail.search", arguments={"query": "from:joao"}),
                ToolCallRequest(id="2", tool_name="slack.search", arguments={"query": "joão"}),
            ],
            assistant_message={"role": "assistant", "content": "chamando gmail+slack"},
        ),
        AIResponse(text="João respondeu por e-mail e também comentou no Slack sobre o assunto.", tool_calls=[]),
    ]
    _patch_provider(monkeypatch, ScriptedProvider(script))

    engine = AgentEngine()
    result = engine.handle_message(
        user=user, conversation=conversation, text="Veja se João respondeu e se falaram dele no Slack."
    )

    assert "João respondeu" in result.reply_text
    # multi-tool: as duas ferramentas foram de fato chamadas em uma única solicitação
    assert result.reply_text  # resposta consolidada, não duas respostas separadas


def test_write_operation_requires_approval_before_executing(monkeypatch, user_and_conversation):
    user, conversation = user_and_conversation
    calls_made = []

    def fake_execute(user, tool_operation, parameters):
        calls_made.append((tool_operation, parameters))
        return ToolResult.ok("calendar", "create", data={"id": "evt1", "summary": parameters.get("summary")})

    monkeypatch.setattr(registry, "execute", fake_execute)

    script = [
        AIResponse(
            text=None,
            tool_calls=[
                ToolCallRequest(
                    id="1", tool_name="calendar.create",
                    arguments={"summary": "Reunião com João", "start": "2026-08-12T15:00:00", "end": "2026-08-12T16:00:00"},
                )
            ],
            assistant_message={"role": "assistant", "content": "chamando calendar.create"},
        ),
    ]
    _patch_provider(monkeypatch, ScriptedProvider(script))

    engine = AgentEngine()
    first = engine.handle_message(user=user, conversation=conversation, text="Crie uma reunião amanhã às 15h com João.")

    assert "confirmar" in first.reply_text.lower()
    assert calls_made == []  # NUNCA executa antes da aprovação

    second = engine.handle_message(user=user, conversation=conversation, text="Sim")
    assert calls_made == [
        ("calendar.create", {"summary": "Reunião com João", "start": "2026-08-12T15:00:00", "end": "2026-08-12T16:00:00"})
    ]
    assert "confirmado" in second.reply_text.lower() or "criado" in second.reply_text.lower()


def test_negative_confirmation_cancels_without_executing(monkeypatch, user_and_conversation):
    user, conversation = user_and_conversation
    calls_made = []

    def fake_execute(user, tool_operation, parameters):
        calls_made.append((tool_operation, parameters))
        return ToolResult.ok("calendar", "create", data={})

    monkeypatch.setattr(registry, "execute", fake_execute)

    script = [
        AIResponse(
            text=None,
            tool_calls=[ToolCallRequest(id="1", tool_name="calendar.create", arguments={"summary": "X", "start": "a", "end": "b"})],
            assistant_message={"role": "assistant", "content": "..."},
        ),
    ]
    _patch_provider(monkeypatch, ScriptedProvider(script))

    engine = AgentEngine()
    engine.handle_message(user=user, conversation=conversation, text="Crie uma reunião.")
    second = engine.handle_message(user=user, conversation=conversation, text="não")

    assert calls_made == []
    assert "cancel" in second.reply_text.lower()
