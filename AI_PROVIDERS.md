# Provedores de IA (Claude / OpenAI)

O Agent Engine depende apenas da interface `AIProvider`
(`integrations/ai_providers/base.py`) — nunca de `anthropic` ou `openai`
diretamente. Isso permite trocar de provedor por configuração.

## Configuração

```env
# escolha 'anthropic' ou 'openai'
DEFAULT_AI_PROVIDER=anthropic

ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-6

OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o
```

## Anthropic (Claude)

- Obtenha a chave em https://console.anthropic.com/settings/keys
- `ClaudeProvider` (`integrations/ai_providers/anthropic_provider.py`) usa o
  SDK oficial `anthropic` e a **Messages API** (`client.messages.create`)
  com `tools=[...]` reais — tool calling nativo, sem prompt engineering
  manual para simular chamadas de função.

### Busca na internet (tool nativa `web_search`)

O `ClaudeProvider` efetivamente usado pelo Agent Engine
(`integrations/claude_provider/adapter.py`) inclui automaticamente a tool
nativa `web_search` da Messages API em toda chamada ao Claude — ela roda no
lado do servidor da Anthropic (nenhum código nosso executa a busca) e não
precisa de nenhuma credencial além do `ANTHROPIC_API_KEY` já configurado.

- `ANTHROPIC_WEB_SEARCH_ENABLED` (padrão `true`): liga/desliga a capacidade.
- `ANTHROPIC_WEB_SEARCH_MAX_USES` (padrão `5`): limite de buscas por turno,
  para controlar custo.

O Claude decide sozinho quando pesquisar (perguntas sobre notícias,
cotações, eventos recentes, qualquer coisa que dependa de dado atual) — não
exige nenhuma ação do usuário nem aprovação, já que é uma consulta.

## OpenAI

- Obtenha a chave em https://platform.openai.com/api-keys
- `OpenAIProvider` (`integrations/ai_providers/openai_provider.py`) usa o
  SDK oficial `openai` e **Chat Completions** (`client.chat.completions.create`)
  com `tools=[...]` no formato de function calling padrão da OpenAI.

## Como o tool calling funciona nesta implementação

1. `AgentEngine` monta a lista de `tools` a partir de `ToolRegistry.all_capabilities()`
   (todas as capabilities de Calendar/Gmail/Slack já registradas).
2. Chama `provider.generate(system_prompt, messages, tools)`.
3. Se o modelo retornar `tool_calls`, o Agent Engine:
   - verifica se a operação exige aprovação (`ApprovalService`);
   - se sim, **para** e pergunta ao usuário antes de executar;
   - se não, executa via `ToolRegistry.execute()` contra a API real;
4. O resultado real é devolvido ao modelo (`provider.build_tool_result_messages`)
   para gerar a resposta final em linguagem natural.
5. Isso se repete por até `MAX_TOOL_ROUNDS = 4` rodadas, cobrindo
   multi-tool (ex.: Gmail + Slack na mesma pergunta).

## Testando localmente sem gastar créditos de API

Os testes automatizados (`integrations/tests/test_ai_providers.py`) mockam
o método do SDK (`client.messages.create` / `client.chat.completions.create`)
diretamente — nenhuma chamada de rede acontece nos testes, mas o código de
parsing e construção de request é exatamente o mesmo usado em produção.
