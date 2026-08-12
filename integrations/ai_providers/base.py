"""
AIProvider — abstração de provedor de IA (§18 Fase 2, §13 Fase 1).

O Agent Engine depende exclusivamente desta interface, nunca de
OpenAI/Anthropic diretamente — permite trocar de provedor por configuração
(DEFAULT_AI_PROVIDER) sem alterar o núcleo do agente.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field


@dataclass
class ToolCallRequest:
    """Uma chamada de ferramenta decidida pelo modelo."""

    id: str
    tool_name: str  # formato '<tool>.<operacao>', ex.: 'calendar.list'
    arguments: dict


@dataclass
class AIResponse:
    """
    Resposta de uma chamada ao modelo.

    Se `tool_calls` não estiver vazio, o Agent Engine deve executar as
    ferramentas e reenviar os resultados ao modelo (loop de tool calling).
    Se `text` estiver presente e `tool_calls` vazio, é a resposta final.

    `assistant_message` guarda a mensagem no formato NATIVO do provider,
    pronta para ser reinserida em `messages` na próxima chamada — evita que
    o Agent Engine precise conhecer o formato interno de cada provider.
    """

    text: str | None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    assistant_message: dict = field(default_factory=dict)


class AIProvider(abc.ABC):
    name: str

    @abc.abstractmethod
    def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AIResponse:
        """
        messages: lista no formato NATIVO do provider (cada provider concreto
        é responsável por produzir e consumir seu próprio formato através de
        `assistant_message` e `build_tool_result_messages`).
        tools: lista de definições de ferramenta no formato genérico
               [{"name", "description", "parameters": <json-schema>}].
        """
        ...

    @abc.abstractmethod
    def build_tool_result_messages(self, tool_calls: list[ToolCallRequest], results: list[dict]) -> list[dict]:
        """
        Constrói a(s) mensagem(ns) a anexar em `messages` para devolver ao
        modelo o resultado da execução de cada tool_call (formato nativo).
        `results` está na mesma ordem de `tool_calls`, cada item é um dict
        (ToolResult.as_dict()).
        """
        ...
