# Slack — Configuração

## 1. Criar o app Slack

1. Acesse https://api.slack.com/apps > "Create New App" > "From scratch".
2. Escolha o workspace onde será instalado.

## 2. Configurar OAuth

Em "OAuth & Permissions":

1. Adicione a **Redirect URL**: `https://SEU_DOMINIO/api/oauth/slack/callback`
2. Em **User Token Scopes** (não Bot Token Scopes — usamos user token para
   poder ler canais/DMs em nome do próprio usuário e usar `search.messages`,
   que só existe como escopo de usuário), adicione:
   ```
   channels:history
   channels:read
   groups:history
   groups:read
   im:history
   im:read
   mpim:history
   search:read
   chat:write
   ```

## 3. Variáveis de ambiente

Em "Basic Information > App Credentials":

```env
SLACK_CLIENT_ID=<client id>
SLACK_CLIENT_SECRET=<client secret>
SLACK_REDIRECT_URI=https://SEU_DOMINIO/api/oauth/slack/callback
```

## 4. Conectar sua conta

1. Acesse `https://SEU_DOMINIO/api/oauth/slack/start?whatsapp_number=<seu número>`
2. Clique em "Conectar Slack" e autorize os escopos.
3. O callback troca o `code` por um **user token (`xoxp-...`)** real via
   `POST https://slack.com/api/oauth.v2.access` e salva criptografado.

## 5. Sobre expiração de token

Por padrão, tokens Slack (sem "Token Rotation" habilitado no app) **não
expiram**. Por isso `SlackAdapter` não implementa refresh automático — se o
usuário revogar o acesso, `health_check`/`execute` retornam `AUTH_ERROR` e o
Agent Engine informa que é necessário reconectar. Se seu workspace exigir
Token Rotation, será necessário implementar refresh análogo ao do Google
(ver `integrations/google_oauth/token_service.py` como referência).

## 6. Operações implementadas

| Tool                        | Endpoint Slack real          | Aprovação |
|------------------------------|-------------------------------|-----------|
| `slack.list_conversations`   | `conversations.list`          | não       |
| `slack.search`                | `search.messages`             | não       |
| `slack.read`                  | `conversations.history`       | não       |
| `slack.replies`               | `conversations.replies`       | não       |
| `slack.send`                  | `chat.postMessage`            | **sim**   |

## 7. Limitação conhecida

`search.messages` é um recurso do Slack cuja disponibilidade pode variar
conforme o plano do workspace (historicamente mais restrito em workspaces
gratuitos). Se retornar `missing_scope` ou erro equivalente, o adapter
propaga o erro real — nunca finge que não há resultados.
