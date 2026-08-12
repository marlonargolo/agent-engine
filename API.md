# Endpoints da API

Todos os endpoints abaixo executam código real (nenhum é apenas
placeholder/documentação).

## Webhook WhatsApp

```
GET  /api/webhooks/whatsapp/    verificação do webhook pela Meta
POST /api/webhooks/whatsapp/    recebimento real de mensagens
```

## OAuth Google

```
GET /api/oauth/google/start?whatsapp_number=<numero>
GET /api/oauth/google/callback?code=...&state=...
```

## OAuth Slack

```
GET /api/oauth/slack/start?whatsapp_number=<numero>
GET /api/oauth/slack/callback?code=...&state=...
```

## Integrações

```
GET /api/integrations/?whatsapp_number=<numero>
    → lista integrações conectadas e seus scopes

GET /api/integrations/status/?whatsapp_number=<numero>
    → health check REAL de cada integração (chama a API de cada provedor)
```

## Agent Engine (para testar sem WhatsApp)

```
POST /api/agent/message/
Content-Type: application/json

{
  "whatsapp_number": "5571999999999",
  "message": "O que tenho amanhã?"
}
```

Resposta (200):
```json
{"reply": "Você tem 2 compromissos amanhã: ..."}
```

Resposta em caso de provedor de IA não configurado (503):
```json
{"error": "ANTHROPIC_API_KEY não configurado. Ver AI_PROVIDERS.md."}
```

## Django Admin (debug — §26)

```
GET /admin/
```

Permite inspecionar: usuários, conversas, mensagens, integrações,
tokens OAuth (valores nunca exibidos em texto puro), tasks, task
executions e audit logs.
