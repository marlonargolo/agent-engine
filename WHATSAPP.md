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

## 5. Imagens e áudio (visão e transcrição de voz)

Além de texto, o agente entende:

- **Imagens**: baixadas via Graph API (`WhatsAppAdapter.download_media`) e
  enviadas ao Claude como content block de visão (base64), junto com a
  legenda da mensagem (se houver). O Claude descreve/analisa a imagem e
  responde no mesmo turno — pode inclusive usar tools normalmente (ex.:
  "aqui está o boleto, me lembra de pagar dia 10" cria um evento na agenda).
  Não requer configuração adicional além do próprio `ANTHROPIC_API_KEY`.
- **Áudio**: a Messages API do Claude não aceita áudio como entrada, então
  o áudio é primeiro transcrito via API de voz da OpenAI (Whisper) e só
  então repassado ao Claude como texto. Requer `OPENAI_API_KEY` configurado
  (ver `.env.example` e `integrations/audio_transcription/`). Sem essa
  chave configurada, o agente informa honestamente que a transcrição não
  está disponível — nunca finge ter entendido o áudio.

### Geração de imagens (ChatGPT/OpenAI assume a tarefa)

Sempre que o usuário pedir para criar, gerar, desenhar ou ilustrar uma
imagem, o Claude aciona a ferramenta `image_generation.generate`
(`integrations/image_generation/`), que chama a API de imagens da OpenAI.
A imagem gerada é entregue como mensagem de imagem no próprio WhatsApp
(upload via `WhatsAppClient.upload_media` + `send_image`), com a resposta
do agente como legenda — não como texto descrevendo a imagem.

- Requer `OPENAI_API_KEY` (a mesma usada para transcrição de áudio) e,
  opcionalmente, `OPENAI_IMAGE_MODEL` (padrão: `gpt-image-1`).
- Não exige confirmação do usuário antes de executar — é um artefato
  gerado e entregue dentro da própria conversa, diferente de ações que
  alteram sistemas externos (e-mail, agenda, Slack).
- Os bytes da imagem nunca são enviados de volta ao Claude como texto —
  isso estouraria o contexto e o custo em tokens. Apenas um resumo (mime
  type, tamanho) volta para o modelo; os bytes trafegam por um canal
  separado (`ToolResult.attachments`) até o WhatsApp.

## 6. Limitações desta versão

- Números de teste da Meta só enviam mensagens para até 5 números
  previamente cadastrados como destinatários de teste.
- Vídeos e documentos recebidos ainda não são processados.
