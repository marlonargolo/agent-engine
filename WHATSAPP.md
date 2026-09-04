# WhatsApp Business Cloud API — Configuração

Integração real via **WhatsApp Business Platform (Cloud API)** da Meta.
Não usa WhatsApp Web, Selenium, QR Code ou automação de navegador.

## 1. Criar o app na Meta

1. Acesse https://developers.facebook.com/apps e crie um app do tipo "Business".
2. Dentro do app, adicione o produto **WhatsApp**.
3. Em "WhatsApp > API Setup" você verá um número de teste já provisionado
   pela Meta, um **Temporary access token** e o **Phone number ID**.
4. Para produção, associe um número de telefone real da sua empresa
   (WhatsApp > Configuração > Números de telefone).

## 2. Obter as credenciais

No painel do app (WhatsApp > API Setup):

- `WHATSAPP_ACCESS_TOKEN`: token de acesso (temporário para testes; para
  produção, gere um **token permanente do sistema** em
  Configurações do App > Usuários do sistema, com permissão
  `whatsapp_business_messaging`).
- `WHATSAPP_PHONE_NUMBER_ID`: ID do número (não é o número de telefone em si).
- `WHATSAPP_APP_SECRET`: em Configurações do App > Básico > "Chave secreta do aplicativo".
  Usado para validar a assinatura HMAC de cada webhook recebido.
- `WHATSAPP_VERIFY_TOKEN`: você mesmo escolhe uma string qualquer (ex.:
  `gerar com: openssl rand -hex 20`). É usada apenas na etapa de verificação do webhook.
- `WHATSAPP_API_VERSION`: versão da Graph API, ex. `v21.0` (confira a versão
  atual em https://developers.facebook.com/docs/graph-api/changelog).

## 3. Configurar o webhook

1. No painel do app: WhatsApp > Configuração > Webhooks.
2. **Callback URL**: `https://SEU_DOMINIO/api/webhooks/whatsapp/`
   (precisa ser HTTPS público — não funciona com `localhost`).
3. **Verify Token**: o mesmo valor de `WHATSAPP_VERIFY_TOKEN` no seu `.env`.
4. Clique em "Verificar e salvar". A Meta vai fazer um `GET` para sua URL
   com `hub.mode`, `hub.verify_token` e `hub.challenge` — nosso endpoint
   (`integrations/whatsapp/views.py::_handle_verification`) responde
   automaticamente.
5. Em "Campos do Webhook", inscreva-se no campo **messages**.

## 4. Testar o envio

Com `WHATSAPP_ACCESS_TOKEN` e `WHATSAPP_PHONE_NUMBER_ID` configurados,
qualquer mensagem recebida no número conectado vai disparar
`POST /api/webhooks/whatsapp/`, que:

1. valida a assinatura `X-Hub-Signature-256` contra `WHATSAPP_APP_SECRET`;
2. persiste a mensagem (`core.models.Message`);
3. chama o `AgentEngine`;
4. envia a resposta de volta via `POST https://graph.facebook.com/{version}/{phone_number_id}/messages`.

## 5. Limitações desta versão

- **Áudio**: mensagens de áudio são recebidas e persistidas, mas a
  transcrição ainda não está implementada — o usuário recebe um aviso
  pedindo para reenviar em texto (ver `integrations/whatsapp/views.py`).
  Download de mídia (`integrations/whatsapp/client.py::download_media`)
  já está pronto para quando a transcrição for adicionada.
- Números de teste da Meta só enviam mensagens para até 5 números
  previamente cadastrados como destinatários de teste.
