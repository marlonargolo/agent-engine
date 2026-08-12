# Deploy — passo a passo

Guia para colocar o Agente Pessoal em produção em um VPS (ex.: o mesmo GCP
VM onde já roda `servicenfe.com.br`), com Docker + PostgreSQL + HTTPS.

## 1. Preparar o VPS

```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-plugin
sudo usermod -aG docker $USER
# relogar para aplicar o grupo docker
```

## 2. Clonar o projeto

```bash
git clone <seu-repositório> agente_pessoal
cd agente_pessoal
```

## 3. Criar o .env

```bash
cp .env.example .env
```

Preencha (ver seções específicas em `WHATSAPP.md`, `GOOGLE.md`, `SLACK.md`,
`AI_PROVIDERS.md` para como obter cada valor):

```env
DJANGO_SECRET_KEY=<gerar: python -c "import secrets; print(secrets.token_urlsafe(50))">
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=seu-dominio.com.br

POSTGRES_DB=agente_pessoal
POSTGRES_USER=agente_pessoal
POSTGRES_PASSWORD=<senha forte>
POSTGRES_HOST=db
POSTGRES_PORT=5432

REDIS_URL=redis://redis:6379/0
AGENT_DEFAULT_TIMEZONE=America/Bahia

TOKEN_ENCRYPTION_KEY=<gerar: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">

ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-6
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o
DEFAULT_AI_PROVIDER=anthropic

WHATSAPP_ACCESS_TOKEN=...
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_VERIFY_TOKEN=...
WHATSAPP_APP_SECRET=...
WHATSAPP_API_VERSION=v21.0

GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_REDIRECT_URI=https://seu-dominio.com.br/api/oauth/google/callback

SLACK_CLIENT_ID=...
SLACK_CLIENT_SECRET=...
SLACK_REDIRECT_URI=https://seu-dominio.com.br/api/oauth/slack/callback
```

## 4. Configurar domínio e HTTPS

Use um proxy reverso na frente do container `web` (porta 8000). Exemplo
com Caddy (gera HTTPS automaticamente via Let's Encrypt):

```bash
sudo apt-get install -y caddy
```

`/etc/caddy/Caddyfile`:
```
seu-dominio.com.br {
    reverse_proxy localhost:8000
}
```

```bash
sudo systemctl restart caddy
```

(Se preferir nginx + certbot, o processo é equivalente — qualquer proxy que
termine TLS e encaminhe para `localhost:8000` funciona.)

## 5. Subir o PostgreSQL e a aplicação

```bash
docker compose --profile "*" up -d db redis
docker compose run --rm web python manage.py migrate --settings=config.settings.production
docker compose run --rm web python manage.py createsuperuser --settings=config.settings.production
docker compose up -d web worker beat
```

## 6. Configurar OAuth Google

Ver `GOOGLE.md`. Resumo:
1. Console do Google Cloud > credenciais OAuth > adicionar
   `https://seu-dominio.com.br/api/oauth/google/callback` como redirect URI.
2. Acesse `https://seu-dominio.com.br/api/oauth/google/start?whatsapp_number=<seu número>` e conecte.

## 7. Configurar OAuth Slack

Ver `SLACK.md`. Resumo:
1. App Slack > OAuth & Permissions > adicionar a mesma redirect URL.
2. Acesse `https://seu-dominio.com.br/api/oauth/slack/start?whatsapp_number=<seu número>` e conecte.

## 8. Configurar o webhook do WhatsApp

Ver `WHATSAPP.md`. Resumo:
1. Painel Meta > WhatsApp > Configuração > Webhooks.
2. Callback URL: `https://seu-dominio.com.br/api/webhooks/whatsapp/`
3. Verify token: o mesmo de `WHATSAPP_VERIFY_TOKEN`.
4. Inscrever-se no campo `messages`.

## 9. Configurar OpenAI e Anthropic

Ver `AI_PROVIDERS.md`. As chaves já foram colocadas no `.env` no passo 3;
não há passo adicional de "conexão" — são chamadas diretas de API.

## 10. Executar os smoke tests

Ver `SMOKE_TEST.md` para o roteiro completo de validação manual.

## Comandos úteis de operação

```bash
# ver logs
docker compose logs -f web

# rodar suíte de testes automatizados dentro do container
docker compose run --rm web env DJANGO_SETTINGS_MODULE=config.settings.testing pytest -q

# aplicar novas migrations após um deploy
docker compose run --rm web python manage.py migrate --settings=config.settings.production

# django admin (verificar mensagens, tool calls, aprovações, audit logs)
# acesse https://seu-dominio.com.br/admin/
```
