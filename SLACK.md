# Slack — Configuração

## 1. Criar o app Slack

1. Acesse https://api.slack.com/apps > "Create New App" > "From scratch".
2. Escolha o workspace onde será instalado.

## 2. Configurar OAuth

Em "OAuth & Permissions":

1. Adicione a **Redirect URL**: `https://SEU_DOMINIO/api/oauth/slack/callback`
2. Em **User Token Scopes** (usados para operar em nome do próprio usuário:
   ler canais/DMs e usar `search.messages`, que só existe como escopo de
   usuário), adicione:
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
3. Em **Bot Token Scopes** (usados apenas para o canal bidirecional — receber
   mensagens no Slack e responder automaticamente, ver seção 6), adicione:
   ```
   app_mentions:read
   im:history
   im:read
   chat:write
   ```
   Deliberadamente **não** incluímos `channels:history`/`message.channels` no
   bot: ele só deve responder quando mencionado (`@bot`) ou em DM direta —
   nunca a toda mensagem de todo canal em que estiver presente.

## 3. Variáveis de ambiente

Em "Basic Information > App Credentials":

```env
SLACK_CLIENT_ID=<client id>
SLACK_CLIENT_SECRET=<client secret>
SLACK_SIGNING_SECRET=<signing secret>
SLACK_OAUTH_REDIRECT_URI=https://SEU_DOMINIO/api/oauth/slack/callback
```

`SLACK_SIGNING_SECRET` está em "Basic Information > App Credentials > Signing
Secret" — usado para validar a assinatura de cada evento recebido (seção 6).

## 4. Conectar sua conta

1. Acesse `https://SEU_DOMINIO/api/oauth/slack/start?whatsapp_number=<seu número>`
2. Clique em "Conectar Slack" e autorize os escopos (de usuário e de bot).
3. O callback troca o `code` por um **user token (`xoxp-...`)** real via
   `POST https://slack.com/api/oauth.v2.access` e salva criptografado,
   associado ao seu `User` (mesmo usuário identificado pelo `whatsapp_number`).
   Também recebe e salva o **bot token (`xoxb-...`)** da instalação do
   workspace (`integrations.models.SlackWorkspace`) — necessário para a
   seção 6. Se o app ainda não tiver os Bot Token Scopes configurados (passo
   2.3), a conexão do usuário funciona normalmente, mas o canal bidirecional
   fica indisponível até reinstalar o app com esses escopos.

## 5. Sobre expiração de token

Por padrão, tokens Slack (sem "Token Rotation" habilitado no app) **não
expiram**. Por isso `SlackAdapter` não implementa refresh automático — se o
usuário revogar o acesso, `health_check`/`execute` retornam `AUTH_ERROR` e o
Agent Engine informa que é necessário reconectar. Se seu workspace exigir
Token Rotation, será necessário implementar refresh análogo ao do Google
(ver `integrations/google_oauth/token_service.py` como referência).

## 6. Canal bidirecional (Slack -> Agent Engine -> Slack)

Além de ser uma ferramenta que o agente usa quando você pede algo pelo
WhatsApp ("procura no Slack..."), o Slack também pode ser um canal de entrada
por si só — a mesma pessoa manda uma DM ou menciona o bot no Slack e recebe a
resposta do mesmo `AgentEngine`, com a mesma memória de conversa, tools e
identidade que ela já usa pelo WhatsApp.

1. No painel do app: **Event Subscriptions** > habilite.
2. **Request URL**: `https://SEU_DOMINIO/api/webhooks/slack/events`. O Slack
   faz um `POST` com `{"type": "url_verification", "challenge": ...}` para
   validar a URL — nosso endpoint (`integrations/slack/views.py::events`)
   responde automaticamente.
3. Em **Subscribe to bot events**, adicione:
   ```
   message.im
   app_mention
   ```
4. Salve e reinstale o app no workspace (necessário sempre que os escopos ou
   eventos mudam).

Como funciona o roteamento: cada evento chega com `team_id` e o ID do usuário
Slack que escreveu (`event.user`). O webhook procura uma `Integration` com
`external_account_id = "<team_id>:<slack_user_id>"` — gravado no passo 4 da
seção anterior — para descobrir de qual `User` (WhatsApp) se trata, e usa o
bot token do workspace (`SlackWorkspace`) para responder via `chat.postMessage`.
Se quem escreveu não tiver conectado sua conta (passo 4), o bot responde
apenas com instruções para conectar — nunca inventa uma resposta como se
fosse o agente pessoal de alguém que não está de fato vinculado.

Por design, o bot só responde a **DM direta** ou **menção explícita**
(`@nome-do-bot`) em um canal — nunca a mensagens de canal não endereçadas a
ele, mesmo que esteja presente nesse canal.

## 7. Operações implementadas (Slack como ferramenta do agente)

| Tool                        | Endpoint Slack real          | Aprovação |
|------------------------------|-------------------------------|-----------|
| `slack.list_conversations`   | `conversations.list`          | não       |
| `slack.search`                | `search.messages`             | não       |
| `slack.read`                  | `conversations.history`       | não       |
| `slack.replies`               | `conversations.replies`       | não       |
| `slack.send`                  | `chat.postMessage`            | **sim**   |

## 8. Limitação conhecida

`search.messages` é um recurso do Slack cuja disponibilidade pode variar
conforme o plano do workspace (historicamente mais restrito em workspaces
gratuitos). Se retornar `missing_scope` ou erro equivalente, o adapter
propaga o erro real — nunca finge que não há resultados.
