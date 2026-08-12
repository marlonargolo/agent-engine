# Troubleshooting

## "ANTHROPIC_API_KEY não configurado" / "OPENAI_API_KEY não configurado"

O `AgentEngine` só instancia o provider quando recebe a primeira mensagem
(lazy init). Confirme que a variável está no `.env` do container `web` e
reinicie: `docker compose restart web`.

## Webhook do WhatsApp retorna 403 na verificação

`hub.verify_token` enviado pela Meta não bate com `WHATSAPP_VERIFY_TOKEN`
no seu `.env`. Copie o valor exato configurado no painel da Meta.

## Webhook retorna 403 ao receber mensagens (não na verificação)

Assinatura HMAC inválida — confirme que `WHATSAPP_APP_SECRET` é o mesmo
valor de "Chave secreta do aplicativo" no painel Meta (não confundir com
o Access Token).

## `AUTH_ERROR` em Calendar ou Gmail

O `access_token` expirou e não havia `refresh_token` válido, ou o usuário
revogou o acesso. Peça para reconectar via
`/api/oauth/google/start?whatsapp_number=...`.

## `AUTH_ERROR` em Slack

Slack não faz refresh automático nesta versão (ver `SLACK.md` §5). Se o
token foi revogado, reconecte via `/api/oauth/slack/start`.

## `missing_scope` no Slack

O app Slack foi instalado com escopos diferentes dos exigidos em
`integrations/slack_oauth/client.py::USER_SCOPES`. Vá em "OAuth &
Permissions" no painel do app Slack, adicione o escopo faltante, reinstale
o app no workspace e refaça a conexão (`/api/oauth/slack/start`).

## Multi-tool não está chamando as duas ferramentas

Confira `MAX_TOOL_ROUNDS` em `agent/engine.py` — o limite padrão é 4
rodadas de tool calling. Se o modelo estiver decidindo chamar as
ferramentas em rodadas separadas em vez de na mesma resposta (comportamento
que varia por modelo/prompt), isso ainda funciona, só usa mais rodadas.

## Erro 500 genérico em qualquer endpoint

Rode com `DJANGO_DEBUG=true` temporariamente em um ambiente de teste (nunca
em produção pública) para ver o traceback completo, ou confira
`docker compose logs -f web` — o `core.logging_filters.StructuredFormatter`
imprime o traceback em `exc_info` no log JSON.

## PostgreSQL: "could not connect to server"

Confirme que o container `db` subiu antes do `web`
(`docker compose up -d db redis` antes de `docker compose up -d web`) e
que `POSTGRES_HOST=db` (nome do serviço no docker-compose, não `localhost`)
no `.env` usado pelo container.

## Testes automatizados falhando localmente

A suíte usa SQLite em memória (`config/settings/testing.py`) e não depende
de Postgres/Redis reais. Rode com:
```bash
DJANGO_SETTINGS_MODULE=config.settings.testing python -m pytest -q
```
Se estiver rodando sem essa variável, os testes vão tentar usar
`config.settings.development` e exigir Postgres real.
