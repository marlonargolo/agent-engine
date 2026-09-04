"""
OpenAIProvider — integração REAL com a API oficial da OpenAI (§12, §19).

Usa o SDK oficial `openai` e Chat Completions com function/tool calling real.
Documentação: https://platform.openai.com/docs/guides/function-calling
"""
from __future__ import annotations

import json

from django.conf import settings
from openai import OpenAI

from .base import AIProvider, AIResponse, ToolCallRequest


class OpenAIProvider(AIProvider):
    name = "openai"

    def __init__(self) -> None:
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY não configurado. Ver AI_PROVIDERS.md.")
        self._client = OpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = settings.OPENAI_MODEL

    def generate(self, *, system_prompt: str, messages: list[dict], tools: list[dict] | None = None) -> AIResponse:
        openai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                },
            }
            for t in (tools or [])
        ]

        openai_messages = [{"role": "system", "content": system_prompt}] + messages

        response = self._client.chat.completions.create(
            model=self._model,
            messages=openai_messages,
            tools=openai_tools or None,
        )

        choice = response.choices[0]
        tool_calls: list[ToolCallRequest] = []
        for call in choice.message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments)
            except json.JSONDecodeError:
                arguments = {}
            tool_calls.append(ToolCallRequest(id=call.id, tool_name=call.function.name, arguments=arguments))

        return AIResponse(
            text=choice.message.content,
            tool_calls=tool_calls,
            raw=response.model_dump(),
            assistant_message=choice.message.model_dump(),
        )

    def build_tool_result_messages(self, tool_calls, results):
        return [
            {"role": "tool", "tool_call_id": call.id, "content": json.dumps(result, ensure_ascii=False)}
            for call, result in zip(tool_calls, results)
        ]
