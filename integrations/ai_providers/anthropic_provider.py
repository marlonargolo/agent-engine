"""
ClaudeProvider — integração REAL com a API oficial da Anthropic (§13, §20).

Usa o SDK oficial `anthropic` e a Messages API com tool use real.
Documentação: https://docs.claude.com/en/api/messages
"""
from __future__ import annotations

import anthropic
from django.conf import settings

from .base import AIProvider, AIResponse, ToolCallRequest


class ClaudeProvider(AIProvider):
    name = "anthropic"

    def __init__(self) -> None:
        if not settings.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY não configurado. Ver AI_PROVIDERS.md.")
        self._client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        self._model = settings.ANTHROPIC_MODEL

    def generate(self, *, system_prompt: str, messages: list[dict], tools: list[dict] | None = None) -> AIResponse:
        anthropic_tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t.get("parameters", {"type": "object", "properties": {}})}
            for t in (tools or [])
        ]

        response = self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            system=system_prompt,
            messages=messages,
            tools=anthropic_tools or anthropic.NOT_GIVEN,
        )

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCallRequest(id=block.id, tool_name=block.name, arguments=block.input or {}))

        return AIResponse(
            text="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            raw=response.model_dump(),
            assistant_message={"role": "assistant", "content": response.content},
        )

    def build_tool_result_messages(self, tool_calls, results):
        import json

        content = [
            {"type": "tool_result", "tool_use_id": call.id, "content": json.dumps(result, ensure_ascii=False)}
            for call, result in zip(tool_calls, results)
        ]
        return [{"role": "user", "content": content}]
