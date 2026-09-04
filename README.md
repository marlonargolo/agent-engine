# Agente Pessoal — Fase 2 (versão operacional)

Assistente pessoal/profissional orientado a ações, acessível via WhatsApp,
que interpreta linguagem natural, consulta Google Calendar, Gmail e Slack
via APIs reais, cruza informações de múltiplas fontes e executa ações
sensíveis somente com aprovação explícita.

## Stack

- Python 3.12 / Django 5 + DRF
- PostgreSQL, Redis + Celery
- Docker / docker-compose
- Anthropic SDK (`anthropic`) e OpenAI SDK (`openai`) para tool calling real
- `cryptography` (Fernet) para tokens OAuth criptografados em repouso

## Rodando localmente

```bash
cp .env.example .env  # preencha os valores reais (ver docs específicas abaixo)
docker compose up --build
```

Testes automatizados (não exigem Postgres/Redis reais nem credenciais de API):

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing python -m pytest -q
```

## Documentação

| Arquivo | Conteúdo |
|---|---|
| `ARCHITECTURE.md` | Visão geral, módulos, fluxo do Agent Engine |
| `WHATSAPP.md` | Como configurar o app Meta e o webhook |
| `GOOGLE.md` | OAuth Google (Calendar + Gmail) |
| `GMAIL.md` | Sintaxe de busca, threads, envio |
| `SLACK.md` | OAuth Slack, escopos, endpoints |
| `AI_PROVIDERS.md` | Claude e OpenAI, como o tool calling funciona |
| `SECURITY.md` | Criptografia de tokens, validação de webhook, auditoria |
| `INTEGRATIONS.md` | Status real de cada integração, incluindo Lovable/Claude Code |
| `API.md` | Todos os endpoints HTTP |
| `DEPLOY.md` | Passo a passo de deploy em VPS |
| `SMOKE_TEST.md` | Roteiro de validação manual pós-deploy |
| `TROUBLESHOOTING.md` | Erros comuns e como resolver |

## Estado desta entrega

Ver a tabela de status completa (REAL / PARTIAL / BLOCKED / NOT_SUPPORTED)
na mensagem de entrega. Resumo:

- **WhatsApp, Google Calendar, Gmail, Slack, OpenAI, Anthropic**: código de
  produção real (OAuth real, HTTP real, sem mocks fora de testes).
- **Lovable, Claude Code**: sem API oficial para o que precisávamos —
  documentado em `INTEGRATIONS.md`, nenhum scraping ou endpoint inventado.
- **43 testes automatizados passando**, cobrindo tool calling, multi-tool,
  fluxo de aprovação, OAuth (com verificação de criptografia), webhook,
  DateResolver e os dois AI providers.
- Migrations e CRUD validados contra um **PostgreSQL real** neste ambiente.
- Chamadas reais às APIs externas (Google/Slack/Meta/OpenAI/Anthropic) não
  puderam ser exercitadas neste sandbox por falta de egress de rede e de
  credenciais reais — ver `SMOKE_TEST.md` para o roteiro de validação no
  seu servidor.
