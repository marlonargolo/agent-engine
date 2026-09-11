"""
Executor (§7, §28) — traduz as capabilities do ToolRegistry para o formato
de tools da API do Claude, e faz a ponte de volta (nome de tool do Claude
-> "<tool>.<operacao>" usado pelo ToolRegistry).

Os nomes de tool do Claude não podem conter ".", por isso mapeamos
"calendar.list" <-> "calendar__list".
"""
from __future__ import annotations

from core.tool_registry import registry as tool_registry

# Ferramentas que não devem ser oferecidas ao Claude como algo que ele "chama":
# - whatsapp.*: é o canal de saída, controlado pelo AgentEngine, não uma
#   decisão do modelo.
# - claude.*: o próprio provedor de IA não se auto-invoca como tool.
# - transcription.*: acionado automaticamente pelo webhook do WhatsApp antes
#   do turno do agente (áudio já chega transcrito em texto), não uma decisão
#   do modelo.
EXCLUDED_TOOL_PREFIXES = ("whatsapp.", "claude.", "transcription.")


def to_claude_tool_name(tool_operation: str) -> str:
    return tool_operation.replace(".", "__")


def from_claude_tool_name(claude_tool_name: str) -> str:
    return claude_tool_name.replace("__", ".")


def build_claude_tools() -> list[dict]:
    tools = []
    for capability in tool_registry.all_capabilities():
        if capability.name.startswith(EXCLUDED_TOOL_PREFIXES):
            continue
        schema = capability.parameters_schema or {}
        if schema.get("type") != "object":
            schema = {"type": "object", "properties": {}}
        tools.append(
            {
                "name": to_claude_tool_name(capability.name),
                "description": capability.description,
                "input_schema": schema,
            }
        )
    return tools
