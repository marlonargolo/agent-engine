# Arquitetura

## Princípio central

```
Usuário → WhatsApp → Agent Engine → { Memory, Planner, Tools } → Result Processor → WhatsApp
```

O `Agent Engine` nunca importa diretamente classes concretas de integração.
Ele depende exclusivamente do `ToolRegistry` (`core/tool_registry.py`), que
descobre ferramentas registradas por cada integração via `IntegrationAdapter`
(`integrations/base.py`). Isso permite adicionar novas integrações (Drive,
Notion, CRM, outros modelos de IA) sem alterar o núcleo do agente.

## Estrutura de módulos

```
config/            settings por ambiente, celery, urls
core/               modelos centrais (User, Conversation, Message,
                    Integration, CredentialReference), ToolRegistry,
                    logging estruturado
agent/
  intent/           interpretação de intenção (Etapa 4+)
  planner/          geração de plano de execução
  context/          resolução de contexto/memória de curto prazo
  executor/         execução de ferramentas selecionadas
  approval/         ApprovalService (níveis de risco §22)
integrations/
  base.py           contrato IntegrationAdapter / ToolResult / ToolCapability
  whatsapp/         Etapa 3
  claude_provider/  Etapa 4
  calendar/         Etapa 5 (CalendarAdapter já implementado em modo mock)
  gmail/            Etapa 7
  slack/            Etapa 8
  lovable/          Etapa 10
memory/             ConversationMemory, OperationalMemory, UserPreferences
scheduler/          Reminder, Routine
events/             EventReference (ponte para o EventEngine)
tasks/              Task, TaskExecution
audit/              AuditLog
```

## Contrato de ferramentas

Toda integração implementa:

```python
class IntegrationAdapter(abc.ABC):
    def connect(self, user) -> ToolResult: ...
    def disconnect(self, user) -> ToolResult: ...
    def health_check(self, user) -> ToolResult: ...
    def capabilities(self) -> list[ToolCapability]: ...
    def execute(self, user, operation, parameters) -> ToolResult: ...
```

`ToolResult.success` é a única fonte de verdade sobre sucesso. Nenhuma
integração pode transformar falha em sucesso, nem inventar dados quando uma
fonte está indisponível (regra fundamental, ver `SECURITY.md` quando criado
na etapa correspondente).

## Níveis de risco (§22)

| Nível | Tipo                  | Aprovação                    |
|-------|-----------------------|-------------------------------|
| 1     | Consulta               | Automática                    |
| 2     | Preparação              | Nunca executa sozinha         |
| 3     | Execução autorizada     | Exige confirmação do usuário  |
| 4     | Automação recorrente    | Só dentro de regra explícita  |

## Plano de etapas

1. **Core + banco + domínio + logs + testes** ✅ (esta entrega)
2. Tool Registry + Integration Adapter + Agent Engine (esqueleto do Agent
   Engine entra junto com esta etapa; lógica de intenção real vem depois)
3. WhatsApp Webhook
4. ClaudeProvider (AIProvider)
5. Google Calendar (OAuth real)
6. Primeiro fluxo end-to-end: "O que tenho amanhã?"
7. Gmail
8. Slack
9. Scheduler + EventEngine + Reminders
10. Lovable (conforme capacidades oficiais confirmadas)

Cada etapa é validada com testes antes de avançar para a próxima.
