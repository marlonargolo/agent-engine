# Google OAuth (Calendar + Gmail) — Configuração

## 1. Criar projeto e credenciais no Google Cloud Console

1. Acesse https://console.cloud.google.com/ e crie (ou selecione) um projeto.
2. Em "APIs e serviços > Biblioteca", ative:
   - **Google Calendar API**
   - **Gmail API**
3. Em "APIs e serviços > Tela de consentimento OAuth":
   - Tipo de usuário: Externo (ou Interno, se Google Workspace).
   - Adicione seu e-mail como usuário de teste enquanto o app não estiver
     publicado/verificado pelo Google.
4. Em "APIs e serviços > Credenciais > Criar credenciais > ID do cliente OAuth":
   - Tipo de aplicativo: **Aplicativo da Web**.
   - URI de redirecionamento autorizado: `https://SEU_DOMINIO/api/oauth/google/callback`

Você receberá um **Client ID** e um **Client Secret**.

## 2. Configurar variáveis de ambiente

```env
GOOGLE_CLIENT_ID=<client id>
GOOGLE_CLIENT_SECRET=<client secret>
GOOGLE_REDIRECT_URI=https://SEU_DOMINIO/api/oauth/google/callback
```

## 3. Conectar sua conta

1. Acesse `https://SEU_DOMINIO/api/oauth/google/start?whatsapp_number=<seu número, ex 5571999999999>`
2. Clique no link "Conectar Google" retornado.
3. Faça login e autorize os escopos solicitados (Calendar + Gmail leitura/envio).
4. Você será redirecionado para `/api/oauth/google/callback`, que troca o
   `code` por `access_token`/`refresh_token` reais (chamada real a
   `https://oauth2.googleapis.com/token`) e salva os tokens **criptografados**
   (ver `core/crypto.py`) vinculados às integrações `google.calendar` e `google.gmail`.

## 4. Escopos solicitados

```
https://www.googleapis.com/auth/calendar
https://www.googleapis.com/auth/gmail.readonly
https://www.googleapis.com/auth/gmail.send
openid
email
```

## 5. Refresh automático

`integrations/google_oauth/token_service.py::get_valid_access_token` verifica
a expiração antes de cada chamada e renova automaticamente via
`refresh_token` (chamada real a `https://oauth2.googleapis.com/token`,
`grant_type=refresh_token`) quando necessário. Se não houver `refresh_token`
válido, a integração retorna `INTEGRATION_UNAVAILABLE` pedindo reconexão —
nunca inventa dados.

## 6. Operações implementadas

| Tool             | Operação Google real                          | Aprovação |
|------------------|------------------------------------------------|-----------|
| `calendar.list`  | `GET /calendars/primary/events`                | não       |
| `calendar.get`   | `GET /calendars/primary/events/{id}`           | não       |
| `calendar.create`| `POST /calendars/primary/events`               | **sim**   |
| `calendar.update`| `PATCH /calendars/primary/events/{id}`         | **sim**   |
| `calendar.delete`| `DELETE /calendars/primary/events/{id}`        | **sim**   |
| `gmail.search`   | `GET /messages` + `GET /messages/{id}`         | não       |
| `gmail.get`      | `GET /messages/{id}?format=full`               | não       |
| `gmail.thread`   | `GET /threads/{id}?format=full`                | não       |
| `gmail.send`     | `POST /messages/send`                          | **sim**   |
