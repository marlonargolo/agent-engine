"""
AgentEngine (§7, §8, §39, §40) — orquestrador central do agente.

Fluxo de um turno de texto:
    histórico + prompt de sistema + tools disponíveis
        -> Claude (com tool use)
        -> ferramentas de baixo risco: executadas automaticamente
        -> ferramentas de risco de execução: pausa e pede aprovação (§22)
        -> registro em AuditLog
        -> texto de resposta

Esta implementação usa o próprio Claude como Intent Engine + Planner
(§13 permite: "Claude poderá ser usado para... classificação; planejamento"),
em vez de um motor de regras separado — simplificação deliberada para a
fundação da Fase 1. Os módulos agent/context, agent/executor e
agent/approval permanecem como pontos de extensão caso um motor de
intenção dedicado seja necessário depois.
"""
from __future__ import annotations

import json
import logging

from audit.models import AuditLog
from core.models import Conversation, Message, User
from core.tool_registry import registry as tool_registry
from memory.models import ConversationMemory

from agent.approval import create_audit_entry, request_approval, resolve_pending_confirmation
from agent.context import build_conversation_history, build_system_prompt
from agent.executor import build_claude_tools, from_claude_tool_name

logger = logging.getLogger("agent")

MAX_TOOL_ITERATIONS = 4


class AgentEngine:
    def __init__(self, claude_provider=None) -> None:
        # injeção de dependência para testes; em produção resolve do
        # ToolRegistry (registrado em integrations/apps.py).
        self._claude_override = claude_provider
        # Anexos binários (ex.: imagem gerada por image_generation.generate)
        # produzidos durante o turno mais recente — nunca passam pelo texto
        # trocado com o Claude (ver ToolResult.attachments), então o
        # webhook do WhatsApp os lê daqui após a chamada para entregá-los.
        self.pending_attachments: list[dict] = []

    def _get_claude(self):
        if self._claude_override is not None:
            return self._claude_override
        return tool_registry.get("claude")

    def handle_inbound_text(
        self, user: User, conversation: Conversation, text: str, external_message_id: str | None = None
    ) -> str:
        self.pending_attachments = []
        history = build_conversation_history(conversation)
        Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.INBOUND,
            content_type=Message.ContentType.TEXT,
            raw_text=text,
            external_message_id=external_message_id or None,
        )
        return self._dispatch_turn(user, conversation, history, turn_content=text, confirmation_text=text)

    def handle_inbound_audio(
        self, user: User, conversation: Conversation, transcription: str, external_message_id: str | None = None
    ) -> str:
        """Processa um áudio já transcrito em texto (§12) — a transcrição em
        si acontece antes, no webhook do WhatsApp, via TranscriptionAdapter."""
        self.pending_attachments = []
        history = build_conversation_history(conversation)
        Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.INBOUND,
            content_type=Message.ContentType.AUDIO,
            raw_text="",
            transcription=transcription,
            external_message_id=external_message_id or None,
        )
        return self._dispatch_turn(
            user, conversation, history, turn_content=transcription, confirmation_text=transcription
        )

    def handle_inbound_image(
        self,
        user: User,
        conversation: Conversation,
        content_blocks: list[dict],
        caption: str = "",
        external_message_id: str | None = None,
    ) -> str:
        """Processa uma imagem recebida, repassando-a ao Claude com suporte a
        visão (content blocks tipo 'image'). `content_blocks` já vem montado
        pelo webhook do WhatsApp (imagem em base64 + legenda, se houver)."""
        self.pending_attachments = []
        history = build_conversation_history(conversation)
        Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.INBOUND,
            content_type=Message.ContentType.IMAGE,
            raw_text=caption or "",
            external_message_id=external_message_id or None,
        )
        return self._dispatch_turn(
            user, conversation, history, turn_content=content_blocks, confirmation_text=caption or ""
        )

    def _dispatch_turn(
        self,
        user: User,
        conversation: Conversation,
        history: list[dict],
        *,
        turn_content: str | list[dict],
        confirmation_text: str,
    ) -> str:
        memory, _ = ConversationMemory.objects.get_or_create(conversation=conversation)
        if memory.pending_confirmation:
            reply = resolve_pending_confirmation(user, conversation, memory, confirmation_text)
        else:
            reply = self._run_turn(user, conversation, turn_content, history)

        Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.OUTBOUND,
            content_type=Message.ContentType.TEXT,
            raw_text=reply,
        )
        return reply

    def _run_turn(
        self, user: User, conversation: Conversation, content: str | list[dict], history: list[dict]
    ) -> str:
        claude = self._get_claude()
        if claude is None:
            logger.error("claude_provider_not_registered")
            return "O motor de IA (Claude) não está disponível nesta instalação."

        messages = history + [{"role": "user", "content": content}]
        system = build_system_prompt(user)
        tools = build_claude_tools()

        for _ in range(MAX_TOOL_ITERATIONS):
            result = claude.execute(user, "generate", {"messages": messages, "system": system, "tools": tools})
            if not result.success:
                error_message = result.error.message if result.error else "erro desconhecido"
                logger.error("claude_generate_failed: %s", error_message, extra={"tool": "claude", "operation": "generate"})
                return (
                    "Não consegui consultar o Claude agora. Não vou inventar uma resposta — "
                    "tente novamente em instantes."
                )

            content = result.data["content"]
            stop_reason = result.data["stop_reason"]
            messages.append({"role": "assistant", "content": content})

            tool_use_blocks = [block for block in content if block.get("type") == "tool_use"]
            if stop_reason != "tool_use" or not tool_use_blocks:
                return self._extract_text(content) or "Não tenho uma resposta no momento."

            approval_target = self._find_approval_needed(tool_use_blocks)
            if approval_target is not None:
                block, tool_operation, capability = approval_target
                return self._request_approval(conversation, content, block, tool_operation, capability, user)

            messages.append({"role": "user", "content": self._execute_tools(user, tool_use_blocks)})

        return "Essa solicitação ficou complexa demais para eu resolver agora — pode reformular de um jeito mais direto?"

    @staticmethod
    def _find_approval_needed(tool_use_blocks: list[dict]):
        for block in tool_use_blocks:
            tool_operation = from_claude_tool_name(block["name"])
            capability = tool_registry.find_capability(tool_operation)
            if capability is not None and capability.requires_approval:
                return block, tool_operation, capability
        return None

    def _execute_tools(self, user: User, tool_use_blocks: list[dict]) -> list[dict]:
        tool_result_blocks = []
        for block in tool_use_blocks:
            tool_operation = from_claude_tool_name(block["name"])
            exec_result = tool_registry.execute(user, tool_operation, block.get("input", {}))
            if exec_result.success and exec_result.attachments:
                self.pending_attachments.extend(exec_result.attachments)
            create_audit_entry(
                user,
                intent=tool_operation,
                tool=tool_operation.split(".")[0],
                operation=tool_operation,
                parameters=block.get("input", {}),
                status=AuditLog.Status.SUCCESS if exec_result.success else AuditLog.Status.FAILED,
                result=exec_result,
            )
            tool_result_blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": json.dumps(exec_result.as_dict(), ensure_ascii=False, default=str),
                }
            )
        return tool_result_blocks

    def _request_approval(self, conversation, content, block, tool_operation, capability, user) -> str:
        text_from_claude = self._extract_text(content)
        description = text_from_claude or f"{capability.description} (parâmetros: {block.get('input', {})})"

        audit_log = create_audit_entry(
            user,
            intent=tool_operation,
            tool=tool_operation.split(".")[0],
            operation=tool_operation,
            parameters=block.get("input", {}),
            status=AuditLog.Status.REQUESTED,
            result=None,
        )
        request_approval(
            conversation,
            tool_operation=tool_operation,
            parameters=block.get("input", {}),
            description=description,
            audit_log=audit_log,
        )
        return f"{description}\n\nDeseja que eu prossiga? Responda 'sim' para confirmar ou 'não' para cancelar."

    @staticmethod
    def _extract_text(content: list[dict]) -> str:
        parts = [block["text"] for block in content if block.get("type") == "text" and block.get("text")]
        return "\n".join(parts).strip()
