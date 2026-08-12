"""
AgentEngine — núcleo de orquestração real (§5, §6 Fase 2; §8 Fase 1).

Fluxo:
    mensagem -> contexto -> LLM (tool calling) -> ToolRegistry -> API real
    -> resultado -> LLM -> resposta final

Este módulo NÃO conhece Gmail/Slack/Calendar diretamente — apenas o
ToolRegistry e o AIProvider selecionado.
"""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from agent.approval.service import ApprovalService
from audit.services import audit_log
from core.models import Conversation, Message
from core.tool_registry import registry
from integrations.ai_providers.factory import get_ai_provider
from memory.models import ConversationMemory

logger = logging.getLogger("agent")

MAX_TOOL_ROUNDS = 4  # evita loop infinito de tool calling (§46 — simplicidade)

SYSTEM_PROMPT_TEMPLATE = """Você é um assistente pessoal e profissional que atende pelo WhatsApp.

Data/hora atual do usuário: {now} (timezone: {timezone})

Você tem acesso a ferramentas para consultar Google Calendar, Gmail e Slack.
Regras obrigatórias:
- NUNCA invente dados. Se uma ferramenta falhar ou não retornar resultado, diga isso ao usuário claramente.
- Para perguntas sobre agenda, e-mails ou Slack, SEMPRE use as ferramentas disponíveis — nunca responda de memória.
- Ao converter expressões relativas de data (hoje, amanhã, sexta-feira, semana que vem etc.) para os parâmetros
  das ferramentas de calendário, use SEMPRE datas absolutas em ISO 8601 calculadas a partir da data/hora atual acima.
- Operações de escrita (criar/editar/excluir evento, enviar e-mail, enviar mensagem no Slack) exigem confirmação
  explícita do usuário antes de executar — a ferramenta retornará esse requisito quando aplicável.
- Responda sempre em português do Brasil, de forma natural e direta. Nunca retorne JSON bruto para o usuário.
- Se faltar uma informação essencial (ex.: data/hora de uma reunião a criar), pergunte antes de agir.
"""


@dataclass
class AgentResult:
    reply_text: str


class AgentEngine:
    def __init__(self, ai_provider_name: str | None = None) -> None:
        self._approval = ApprovalService()
        self._ai_provider_name = ai_provider_name

    # ------------------------------------------------------------------
    def handle_message(self, *, user, conversation: Conversation, text: str) -> AgentResult:
        memory, _ = ConversationMemory.objects.get_or_create(conversation=conversation)

        # Fluxo de aprovação pendente (§22, §33): se há uma ação aguardando
        # confirmação, a mensagem atual é interpretada como resposta a ela
        # ANTES de qualquer nova interpretação de intenção pelo LLM.
        if memory.pending_confirmation:
            return self._handle_pending_confirmation(user, conversation, memory, text)

        return self._run_agent_loop(user, conversation, memory, text)

    # ------------------------------------------------------------------
    def _handle_pending_confirmation(self, user, conversation, memory, text: str) -> AgentResult:
        pending = memory.pending_confirmation

        if self._approval.is_affirmative(text):
            tool_operation = pending["tool_operation"]
            arguments = pending["arguments"]

            audit_log(
                user=user, intent="agent.approval_granted", tool=tool_operation.split(".")[0],
                operation=tool_operation.split(".", 1)[1], status="success",
                parameters_safe=arguments, approved_at=dt.datetime.now(dt.timezone.utc),
            )

            result = registry.execute(user, tool_operation, arguments)
            audit_log(
                user=user, intent="agent.tool_executed", tool=result.source, operation=result.operation,
                status="success" if result.success else "failed",
                parameters_safe=arguments, result_safe=result.data if isinstance(result.data, dict) else {"data": result.data},
                error_code=result.error.code.value if result.error else None,
                executed_at=dt.datetime.now(dt.timezone.utc),
            )

            memory.pending_confirmation = {}
            memory.save(update_fields=["pending_confirmation", "updated_at"])

            if result.success:
                reply = f"Pronto, confirmado! {self._describe_result(tool_operation, result.data)}"
            else:
                reply = f"Tentei executar, mas houve um erro: {result.error.message}"
            self._persist_outbound(conversation, reply)
            return AgentResult(reply_text=reply)

        if self._approval.is_negative(text):
            memory.pending_confirmation = {}
            memory.save(update_fields=["pending_confirmation", "updated_at"])
            reply = "Tudo bem, cancelei essa ação."
            self._persist_outbound(conversation, reply)
            return AgentResult(reply_text=reply)

        # Nem afirmativo nem negativo claro: mantemos a confirmação pendente
        # e pedimos uma resposta direta, em vez de adivinhar (§35, §6).
        reply = "Só para confirmar: você quer que eu prossiga com essa ação? Responda 'sim' ou 'não'."
        self._persist_outbound(conversation, reply)
        return AgentResult(reply_text=reply)

    # ------------------------------------------------------------------
    def _run_agent_loop(self, user, conversation, memory, text: str) -> AgentResult:
        provider = get_ai_provider(self._ai_provider_name)
        tools = self._build_tool_definitions()
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            now=dt.datetime.now().astimezone().isoformat(), timezone=getattr(user, "timezone", "America/Bahia")
        )

        messages = self._build_initial_messages(conversation, text)

        for _round in range(MAX_TOOL_ROUNDS):
            response = provider.generate(system_prompt=system_prompt, messages=messages, tools=tools)

            if not response.tool_calls:
                final_text = response.text or "Não consegui gerar uma resposta no momento."
                self._persist_outbound(conversation, final_text)
                return AgentResult(reply_text=final_text)

            messages.append(response.assistant_message)

            results_for_model: list[dict] = []
            for call in response.tool_calls:
                pending_reply = self._maybe_require_approval(user, memory, call)
                if pending_reply is not None:
                    self._persist_outbound(conversation, pending_reply)
                    return AgentResult(reply_text=pending_reply)

                tool_result = registry.execute(user, call.tool_name, call.arguments)
                audit_log(
                    user=user, intent="agent.tool_executed", tool=tool_result.source,
                    operation=tool_result.operation, status="success" if tool_result.success else "failed",
                    parameters_safe=call.arguments,
                    result_safe=tool_result.data if isinstance(tool_result.data, dict) else {"data": tool_result.data},
                    error_code=tool_result.error.code.value if tool_result.error else None,
                    executed_at=dt.datetime.now(dt.timezone.utc),
                )
                results_for_model.append(tool_result.as_dict())

            messages.extend(provider.build_tool_result_messages(response.tool_calls, results_for_model))

        fallback = "Não consegui concluir sua solicitação em tempo hábil. Pode reformular ou tentar novamente?"
        self._persist_outbound(conversation, fallback)
        return AgentResult(reply_text=fallback)

    # ------------------------------------------------------------------
    def _maybe_require_approval(self, user, memory, call) -> str | None:
        """Retorna o texto de confirmação se a ferramenta exigir aprovação,
        ou None se pode executar direto (§22)."""
        if not self._approval.requires_approval(call.tool_name):
            return None

        memory.pending_confirmation = {"tool_operation": call.tool_name, "arguments": call.arguments}
        memory.save(update_fields=["pending_confirmation", "updated_at"])

        description = self._describe_pending_action(call.tool_name, call.arguments)
        return f"{description}\n\nDeseja confirmar? (sim/não)"

    @staticmethod
    def _describe_pending_action(tool_operation: str, arguments: dict) -> str:
        if tool_operation == "calendar.create":
            return (
                f"Vou criar o evento '{arguments.get('summary')}' de {arguments.get('start')} até {arguments.get('end')}."
            )
        if tool_operation == "calendar.delete":
            return f"Vou excluir o evento {arguments.get('event_id')}."
        if tool_operation == "calendar.update":
            return f"Vou atualizar o evento {arguments.get('event_id')}."
        if tool_operation == "gmail.send":
            return f"Vou enviar um e-mail para {arguments.get('to')} com o assunto '{arguments.get('subject')}'."
        if tool_operation == "slack.send":
            return f"Vou enviar no Slack (canal {arguments.get('channel_id')}): \"{arguments.get('text')}\""
        return f"Vou executar a ação '{tool_operation}' com os parâmetros informados."

    @staticmethod
    def _describe_result(tool_operation: str, data) -> str:
        if tool_operation == "calendar.create" and isinstance(data, dict):
            return f"Evento '{data.get('summary')}' criado."
        if tool_operation == "gmail.send" and isinstance(data, dict):
            return "E-mail enviado."
        if tool_operation == "slack.send":
            return "Mensagem enviada no Slack."
        return "Ação executada."

    # ------------------------------------------------------------------
    def _build_tool_definitions(self) -> list[dict]:
        definitions = []
        for cap in registry.all_capabilities():
            definitions.append(
                {
                    "name": cap.name,
                    "description": cap.description,
                    "parameters": cap.parameters_schema or {"type": "object", "properties": {}},
                }
            )
        return definitions

    def _build_initial_messages(self, conversation: Conversation, text: str) -> list[dict]:
        self._persist_inbound_if_new(conversation, text)
        # Contexto de curto prazo (§10.1, §30): últimas mensagens da conversa.
        recent = list(conversation.messages.order_by("-created_at")[:10])[::-1]
        messages = []
        for msg in recent:
            role = "user" if msg.direction == Message.Direction.INBOUND else "assistant"
            content = msg.transcription or msg.raw_text
            if content:
                messages.append({"role": role, "content": content})
        return messages

    @staticmethod
    def _persist_inbound_if_new(conversation: Conversation, text: str) -> None:
        # A mensagem já é persistida pelo webhook antes de chamar o Agent
        # Engine (ver integrations/whatsapp/views.py); este método existe
        # para permitir uso do AgentEngine fora do fluxo de webhook (ex.:
        # testes e o endpoint POST /api/agent/message/) sem duplicar lógica.
        last = conversation.messages.order_by("-created_at").first()
        if last is None or last.raw_text != text or last.direction != Message.Direction.INBOUND:
            Message.objects.create(
                conversation=conversation,
                direction=Message.Direction.INBOUND,
                content_type=Message.ContentType.TEXT,
                raw_text=text,
            )

    @staticmethod
    def _persist_outbound(conversation: Conversation, text: str) -> None:
        Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.OUTBOUND,
            content_type=Message.ContentType.TEXT,
            raw_text=text,
        )
