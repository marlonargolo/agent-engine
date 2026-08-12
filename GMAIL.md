# Gmail — Notas específicas

O Gmail usa o **mesmo fluxo OAuth do Google** (ver `GOOGLE.md`) — não há um
passo de configuração separado. Este documento cobre apenas o
comportamento específico do adapter (`integrations/gmail/adapter.py`).

## Sintaxe de busca

`gmail.search` aceita a sintaxe nativa de busca do Gmail no parâmetro `query`:

```
from:joao@example.com
subject:"projeto X"
after:2026/08/10 before:2026/08/11
is:unread
```

Referência oficial: https://support.google.com/mail/answer/7190

## Threads

Quando a pergunta do usuário exige entender uma conversa inteira
("o que o João respondeu?"), o Agent Engine deve preferir `gmail.thread`
em vez de `gmail.get` isolado — o adapter recupera **todas** as mensagens
da thread, não apenas o snippet.

## Envio (`gmail.send`)

Sempre passa pelo `ApprovalService` — o Agent Engine nunca envia sem
confirmação explícita do usuário (ver §33/§22 da especificação). O e-mail é
construído como MIME real (`email.mime.text.MIMEText`) e enviado via
`POST /messages/send` com o `raw` em base64url, conforme a API oficial.

## Limitações desta versão

- `gmail.draft` (criar rascunho sem enviar) não foi implementado nesta
  entrega — apenas `send` direto (com aprovação). Pode ser adicionado
  depois sem alterar o Agent Engine, apenas com uma nova capability no adapter.
- Anexos não são suportados no envio.
