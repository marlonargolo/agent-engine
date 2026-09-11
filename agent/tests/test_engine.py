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


@pytest.mark.django_db
def test_image_generation_attachment_is_collected_but_never_sent_back_to_claude(user_and_conversation, monkeypatch):
    """A imagem gerada (image_generation.generate) precisa chegar ao usuário
    via WhatsApp, mas os bytes NUNCA devem trafegar de volta para o Claude
    como parte do tool_result (custo de tokens e vazamento de payload
    binário) — ver ToolResult.attachments em integrations/base.py."""
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider(
        [
            _tool_use_result("image_generation__generate", {"prompt": "um gato astronauta"}),
            _text_result("Prontinho, gerei a imagem do gato astronauta!"),
        ]
    )
    engine = AgentEngine(claude_provider=claude)

    fake_image_result = ToolResult.ok(
        source="image_generation",
        operation="generate",
        data={"generated": True, "mime_type": "image/png", "size_bytes": 3},
        attachments=[{"bytes": b"abc", "mime_type": "image/png", "caption": "um gato astronauta"}],
    )
    from agent import engine as engine_module

    monkeypatch.setattr(engine_module.tool_registry, "execute", lambda user, op, params: fake_image_result)

    reply = engine.handle_inbound_text(user, conversation, "gera uma imagem de um gato astronauta")

    assert reply == "Prontinho, gerei a imagem do gato astronauta!"
    assert engine.pending_attachments == [{"bytes": b"abc", "mime_type": "image/png", "caption": "um gato astronauta"}]
    second_call_messages = claude.calls[1]["parameters"]["messages"]
    tool_result_content = second_call_messages[-1]["content"][0]["content"]
    assert "abc" not in tool_result_content
    assert "attachments" not in tool_result_content


@pytest.mark.django_db
def test_handle_inbound_text_resets_pending_attachments_between_calls(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider([_text_result("oi")])
    engine = AgentEngine(claude_provider=claude)
    engine.pending_attachments = [{"bytes": b"leftover", "mime_type": "image/png"}]

    engine.handle_inbound_text(user, conversation, "oi")

    assert engine.pending_attachments == []


@pytest.mark.django_db
def test_handle_inbound_audio_persists_transcription_and_uses_it_as_prompt(user_and_conversation):
    """§12 — o áudio já chega transcrito (a transcrição em si acontece no
    webhook, via TranscriptionAdapter); o AgentEngine só precisa persistir a
    transcrição e tratá-la como o texto do turno."""
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider([_text_result("Você não tem nada agendado para amanhã.")])
    engine = AgentEngine(claude_provider=claude)

    reply = engine.handle_inbound_audio(user, conversation, "O que eu tenho amanhã?", external_message_id="wamid.audio1")

    assert reply == "Você não tem nada agendado para amanhã."
    inbound = Message.objects.get(conversation=conversation, direction=Message.Direction.INBOUND)
    assert inbound.content_type == Message.ContentType.AUDIO
    assert inbound.transcription == "O que eu tenho amanhã?"
    assert inbound.raw_text == ""
    first_call_messages = claude.calls[0]["parameters"]["messages"]
    assert first_call_messages[-1]["content"] == "O que eu tenho amanhã?"


@pytest.mark.django_db
def test_handle_inbound_image_sends_vision_content_blocks_to_claude(user_and_conversation):
    user, conversation = user_and_conversation
    claude = _FakeClaudeProvider([_text_result("Essa é uma nota fiscal no valor de R$ 50.")])
    engine = AgentEngine(claude_provider=claude)
    content_blocks = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "ZmFrZQ=="}},
        {"type": "text", "text": "quanto é isso?"},
    ]

    reply = engine.handle_inbound_image(
        user, conversation, content_blocks, caption="quanto é isso?", external_message_id="wamid.img1"
    )

    assert reply == "Essa é uma nota fiscal no valor de R$ 50."
    inbound = Message.objects.get(conversation=conversation, direction=Message.Direction.INBOUND)
    assert inbound.content_type == Message.ContentType.IMAGE
    assert inbound.raw_text == "quanto é isso?"
    first_call_messages = claude.calls[0]["parameters"]["messages"]
    assert first_call_messages[-1]["content"] == content_blocks
