# Agente Pessoal — Fase 1

Assistente pessoal/profissional orientado a ações, acessível via WhatsApp,
que interpreta linguagem natural, consulta múltiplas ferramentas (Gmail,
Slack, Google Calendar, Lovable), cruza informações e executa ações com
aprovação quando necessário.

Este repositório está em desenvolvimento incremental. Ver `ARCHITECTURE.md`
para a visão geral e o estado de cada etapa.

## Stack

- Python 3.12 / Django 5 + DRF
- PostgreSQL
- Redis + Celery (fila e scheduler)
- Docker / docker-compose

## Rodando localmente

```bash
cp .env.example .env  # preencha os valores reais
docker compose up --build
```

Sem Docker (dev rápido, banco SQLite de teste):

```bash
pip install -r requirements.txt
python manage.py migrate --settings=config.settings.development
python manage.py runserver --settings=config.settings.development
```

## Testes

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing python -m pytest -q
```

## Estado atual (Etapa 1 concluída)

- [x] Projeto Django com apps modulares (`agent`, `integrations`, `memory`,
      `scheduler`, `events`, `tasks`, `audit`, `core`)
- [x] Configuração por ambiente (`development` / `testing` / `production`)
- [x] Modelo de dados inicial (User, Conversation, Message, Integration,
      CredentialReference, Task, TaskExecution, Reminder, Routine,
      EventReference, Memory\*, AuditLog)
- [x] Contrato `IntegrationAdapter` / `ToolResult` / `ToolCapability`
- [x] `ToolRegistry` central
- [x] Primeiro adapter real (`CalendarAdapter`, modo mock honesto até a
      Etapa 5, quando o OAuth do Google é implementado)
- [x] Logging estruturado com redação automática de secrets
- [x] Testes unitários (13 passando)
- [ ] WhatsApp Webhook — Etapa 3
- [ ] ClaudeProvider — Etapa 4
- [ ] Google Calendar real (OAuth) — Etapa 5
- [ ] Gmail — Etapa 7
- [ ] Slack — Etapa 8
- [ ] Scheduler / EventEngine / Reminders — Etapa 9
- [ ] Lovable — Etapa 10 (conforme capacidades oficiais confirmadas)

Ver plano completo de etapas em `ARCHITECTURE.md`.
