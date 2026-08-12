# Segurança

## Credenciais

- Nenhum secret é hardcoded no código. Tudo vem de variáveis de ambiente
  (ver `.env.example`).
- Tokens OAuth (Google, Slack) são **sempre criptografados em repouso**
  usando Fernet (AES-128-CBC + HMAC) — ver `core/crypto.py` e
  `integrations/models.py::OAuthToken`. A chave (`TOKEN_ENCRYPTION_KEY`)
  vem de variável de ambiente, nunca do código.
- Gere a chave de produção com:
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- Em produção real, o ideal é armazenar `TOKEN_ENCRYPTION_KEY` em um secret
  manager gerenciado (GCP Secret Manager, AWS Secrets Manager, Vault) em vez
  de apenas uma variável de ambiente — esta entrega cobre o requisito
  mínimo (nunca texto puro no banco), mas não substitui um secret manager
  dedicado para a chave em si.

## Webhook do WhatsApp

- Toda requisição `POST` é validada contra `X-Hub-Signature-256` usando
  HMAC-SHA256 com `WHATSAPP_APP_SECRET` (`integrations/whatsapp/views.py::_verify_signature`).
  Requisições sem assinatura válida são rejeitadas com HTTP 403 e nunca
  processadas.
- A verificação `GET` (`hub.mode`/`hub.verify_token`/`hub.challenge`) só
  responde ao challenge se `hub.verify_token` bater exatamente com
  `WHATSAPP_VERIFY_TOKEN`.

## Logging

- `core/logging_filters.py` redige automaticamente qualquer valor de log
  que pareça um secret (por nome de campo — `access_token`, `password`,
  etc. — e por heurística de string longa tipo-token).
- `AuditLog` (`audit/services.py::audit_log`) aplica a mesma redução a
  `parameters_safe`/`result_safe` antes de persistir — nenhum token aparece
  no banco de auditoria.

## Estado de OAuth em memória de processo

As views `google_oauth_start`/`slack_oauth_start` guardam o `state` do
OAuth em um dicionário em memória de processo (`_pending_states`). Isso
funciona para um único processo/worker, mas **não é adequado para múltiplos
workers/processos em produção** (o callback pode cair em um worker
diferente do que gerou o `state`). Para produção com múltiplos workers,
trocar por um cache compartilhado (Redis, já disponível na stack) com TTL
curto — é uma melhoria pontual e isolada, não estrutural.

## Menor privilégio

- Cada integração solicita apenas os scopes que efetivamente usa (ver
  `GOOGLE.md` e `SLACK.md` para a lista exata).
- Nenhuma integração reutiliza cegamente o token de outra — `CalendarAdapter`
  e `GmailAdapter` buscam cada um sua própria `Integration` (`google.calendar`
  vs `google.gmail`), mesmo compartilhando o mesmo OAuth code na prática.

## Aprovação de ações sensíveis

Toda operação de escrita (`calendar.create/update/delete`, `gmail.send`,
`slack.send`) está marcada com `requires_approval=True` na capability do
adapter. O `AgentEngine` NUNCA executa essas operações sem que o usuário
responda "sim" a uma pergunta de confirmação explícita — ver
`agent/tests/test_engine.py::test_write_operation_requires_approval_before_executing`.

## TLS / HTTPS

- `config/settings/production.py` força `SECURE_SSL_REDIRECT`,
  `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` e HSTS.
- O WhatsApp Cloud API exige HTTPS público para o webhook — TLS deve ser
  terminado no seu proxy reverso (nginx/Caddy) ou balanceador, conforme
  `DEPLOY.md`.
