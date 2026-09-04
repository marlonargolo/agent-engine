"""
Testes de ponta a ponta do AgentEngine (§39, §40, §45) — o Claude é sempre
substituído por um fake determinístico; nunca chamamos a API real.
"""
import copy

import pytest

from agent.engine import AgentEngine
from audit.models import AuditLog
from core.models import Conversation, Message, User
from integrations.base import ErrorCode, ToolResult


class _FakeClaudeProvider:
    """Devolve, em sequência, uma lista de ToolResult pré-programados —
    simula os múltiplos turnos de tool use sem depender da rede."""

    name = "claude"

    def __init__(self, results: list[ToolResult]):
        self._results = list(results)
        self.calls: list[dict] = []

    def execute(self, user, operation, parameters):
        # Deep copy: 'messages' é mutado in-place pelo AgentEngine a cada
        # iteração do loop, então precisamos de um snapshot do estado no
        # momento exato da chamada, não uma referência ao objeto final.
        self.calls.append({"operation": operation, "parameters": copy.deepcopy(parameters)})
        return self._results.pop(0)


def _text_result(text: str) -> ToolResult:
    return ToolResult.ok(
        source="claude",
        operation="generate",
        data={"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "id": "msg_x"},
    )


def _tool_use_result(tool_name: str, tool_input: dict, tool_use_id: str = "toolu_1", text: str | None = None) -> ToolResult:
    content = []
    if text:
        content.append({"type": "text", "text": text})
    content.append({"type": "tool_use", "id": tool_use_id, "name": tool_name, "input": tool_input})
    return ToolResult.ok(
        source="claude",
        operation="generate",
        data={"content": content, "stop_reason": "tool_use", "id": "msg_y"},
    )


@pytest.fixture
def user_and_conversation(db):
    user = User.objects.create(whatsapp_number="5511999999999", display_name="Marlon")
    conversation = Conversation.objects.create(user=user, channel="whatsapp")
    return user, conversation


@pytest.mark.django_db
def test_simple_turn_without_tools(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider([_text_result("Oi! Como posso ajudar?")])
    engine = AgentEngine(claude_provider=claude)

    reply = engine.handle_inbound_text(user, conversation, "oi")

    assert reply == "Oi! Como posso ajudar?"
    assert Message.objects.filter(conversation=conversation, direction=Message.Direction.INBOUND).count() == 1
    assert Message.objects.filter(conversation=conversation, direction=Message.Direction.OUTBOUND).count() == 1
    assert AuditLog.objects.count() == 0


@pytest.mark.django_db
def test_low_risk_tool_executes_automatically(user_and_conversation):
    """§45 — 'O que tenho amanhã?' deve consultar calendar.list (mock,
    lista vazia) automaticamente, sem pedir aprovação."""
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result("calendar__list", {"time_min": "2026-08-23T00:00:00", "time_max": "2026-08-23T23:59:59"}),
            _text_result("Você não tem nada agendado para amanhã."),
        ]
    )
    engine = AgentEngine(claude_provider=claude)

    reply = engine.handle_inbound_text(user, conversation, "O que tenho amanhã?")

    assert reply == "Você não tem nada agendado para amanhã."
    audit = AuditLog.objects.get()
    assert audit.tool == "calendar"
    assert audit.operation == "calendar.list"
    assert audit.status == AuditLog.Status.SUCCESS
    # o segundo turno enviado ao Claude deve conter o tool_result
    second_call_messages = claude.calls[1]["parameters"]["messages"]
    assert second_call_messages[-1]["content"][0]["type"] == "tool_result"


@pytest.mark.django_db
def test_high_risk_tool_requires_approval_and_never_executes_immediately(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result(
                "calendar__create",
                {"summary": "Reunião com João", "start": "2026-08-23T15:00:00", "end": "2026-08-23T15:30:00"},
                text="Vou criar uma reunião com João amanhã às 15h.",
            )
        ]
    )
    engine = AgentEngine(claude_provider=claude)

    reply = engine.handle_inbound_text(user, conversation, "Marca uma reunião com João amanhã às 15h")

    assert "Deseja que eu prossiga?" in reply
    assert "Vou criar uma reunião com João amanhã às 15h." in reply
    audit = AuditLog.objects.get()
    assert audit.status == AuditLog.Status.REQUESTED
    assert audit.operation == "calendar.create"
    conversation.refresh_from_db()
    assert conversation.memory.pending_confirmation["tool_operation"] == "calendar.create"


@pytest.mark.django_db
def test_confirmation_yes_executes_the_pending_action(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result(
                "calendar__create",
                {"summary": "Reunião", "start": "2026-08-23T15:00:00", "end": "2026-08-23T15:30:00"},
                text="Vou criar a reunião.",
            )
        ]
    )
    engine = AgentEngine(claude_provider=claude)
    engine.handle_inbound_text(user, conversation, "Marca uma reunião amanhã às 15h")

    reply = engine.handle_inbound_text(user, conversation, "sim")

    # CalendarAdapter em modo mock recusa 'create' honestamente (não está conectado).
    assert "Não consegui concluir essa ação." in reply
    audit = AuditLog.objects.get(operation="calendar.create")
    assert audit.status == AuditLog.Status.FAILED
    conversation.memory.refresh_from_db()
    assert conversation.memory.pending_confirmation == {}


@pytest.mark.django_db
def test_confirmation_no_cancels_without_executing(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result(
                "calendar__create",
                {"summary": "Reunião", "start": "2026-08-23T15:00:00", "end": "2026-08-23T15:30:00"},
                text="Vou criar a reunião.",
            )
        ]
    )
    engine = AgentEngine(claude_provider=claude)
    engine.handle_inbound_text(user, conversation, "Marca uma reunião amanhã às 15h")

    reply = engine.handle_inbound_text(user, conversation, "não, deixa pra lá")

    assert reply == "Ok, não vou realizar essa ação."
    audit = AuditLog.objects.get(operation="calendar.create")
    assert audit.status == AuditLog.Status.REJECTED
    conversation.memory.refresh_from_db()
    assert conversation.memory.pending_confirmation == {}


@pytest.mark.django_db
def test_ambiguous_confirmation_reply_asks_again_without_executing(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result(
                "calendar__create",
                {"summary": "Reunião", "start": "2026-08-23T15:00:00", "end": "2026-08-23T15:30:00"},
                text="Vou criar a reunião.",
            )
        ]
    )
    engine = AgentEngine(claude_provider=claude)
    engine.handle_inbound_text(user, conversation, "Marca uma reunião amanhã às 15h")

    reply = engine.handle_inbound_text(user, conversation, "talvez")

    assert "Não entendi sua resposta" in reply
    conversation.memory.refresh_from_db()
    assert conversation.memory.pending_confirmation != {}
    assert AuditLog.objects.get(operation="calendar.create").status == AuditLog.Status.REQUESTED


@pytest.mark.django_db
def test_claude_failure_never_reported_as_success(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [ToolResult.fail(source="claude", operation="generate", code=ErrorCode.EXTERNAL_SERVICE_ERROR, message="timeout")]
    )
    engine = AgentEngine(claude_provider=claude)

    reply = engine.handle_inbound_text(user, conversation, "oi")

    assert "Não consegui consultar o Claude" in reply
    assert AuditLog.objects.count() == 0
