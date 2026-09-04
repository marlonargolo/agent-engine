# Smoke Test — validação manual pós-deploy

Execute estes 4 testes, nesta ordem, depois de completar `DEPLOY.md`.
Todos exigem: WhatsApp conectado, Google conectado (Calendar + Gmail),
Slack conectado, e `DEFAULT_AI_PROVIDER` configurado com uma API key válida.

## Pré-requisito: confirmar integrações conectadas

```bash
curl "https://seu-dominio.com.br/api/integrations/status/?whatsapp_number=<seu número>"
```

Esperado: `calendar`, `gmail`, `slack` todos com `"status": "connected"`
dentro de `health_check`. Se algum retornar `NOT_CONFIGURED`/`AUTH_ERROR`,
volte para `GOOGLE.md`/`SLACK.md`.

## Teste 1 — Calendar

Envie pelo WhatsApp:
```
O que tenho amanhã?
```

Esperado:
```
WhatsApp → Webhook → AgentEngine → LLM decide calendar.list
→ Google Calendar API real → LLM formula resposta → WhatsApp responde
```

Verificação no Admin (`/admin/audit/auditlog/`): deve existir um AuditLog
com `tool=calendar`, `operation=list`, `status=success` (ou `failed` com
`error_code` real, se a API do Google retornar erro).

## Teste 2 — Gmail

Envie:
```
Procure meus e-mails de ontem.
```

Esperado: AuditLog com `tool=gmail`, `operation=search`.

## Teste 3 — Slack

Envie:
```
Procure no Slack mensagens sobre o projeto X.
```

Esperado: AuditLog com `tool=slack`, `operation=search`.

## Teste 4 — Multi-tool (obrigatório)

Envie:
```
Veja se João respondeu meu e-mail e se falaram dele no Slack.
```

Esperado: **dois** AuditLogs na mesma janela de tempo — um `tool=gmail`
outro `tool=slack` — seguidos de uma única resposta consolidada no
WhatsApp (não duas mensagens separadas).

## Teste 5 — Aprovação (Calendar create)

Envie:
```
Crie uma reunião amanhã às 15h com João.
```

Esperado: o agente responde pedindo confirmação ("Deseja confirmar?
(sim/não)") e **NÃO** cria o evento ainda — confirme checando o Google
Calendar diretamente, o evento não deve existir.

Responda:
```
Sim
```

Esperado: agora sim o evento é criado — confira no Google Calendar. Um
AuditLog com `tool=calendar`, `operation=create`, `status=success` deve
existir, com `approved_at` preenchido antes de `executed_at`.

## O que fazer se algo falhar

- Resposta genérica de erro no WhatsApp → confira `docker compose logs -f web`
  para o `RuntimeError`/`ToolResult.error` real.
- Nenhuma resposta chega no WhatsApp → confira se o webhook está com
  assinatura válida (`WHATSAPP_APP_SECRET` correto) e se a Callback URL
  está acessível publicamente via HTTPS.
- `AUTH_ERROR` em Calendar/Gmail → refaça o fluxo OAuth do Google
  (`/api/oauth/google/start`).
- `AUTH_ERROR` em Slack → refaça o fluxo OAuth do Slack
  (`/api/oauth/slack/start`).
