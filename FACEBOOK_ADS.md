# Facebook Ads (Meta Marketing API) — Configuração

Integração real via **Meta Marketing API**, somente leitura: a IA consulta
campanhas e métricas de desempenho (gasto, impressões, cliques, CTR, CPC,
CPM, alcance, conversões) da conta de anúncios conectada por cada usuário.
Não cria, edita, pausa nem exclui campanhas nesta versão.

## O problema que isto resolve

O App do Facebook Developers fica na **sua** conta de desenvolvedor. Um
cliente que queira usar o agente para consultar a **própria** conta de
anúncios normalmente precisaria de um papel nesse App (Admin/Developer/
Tester) — e conceder isso passa pela verificação de identidade de
desenvolvedor da Meta, que pode recusar a conta do cliente (exatamente o
bloqueio que motivou este desenho).

Por isso o agente suporta **duas formas independentes** do cliente conectar
a própria conta, nenhuma delas exigindo papel de desenvolvedor no App:

| Forma | O cliente precisa de conta de desenvolvedor aprovada? | Exige Revisão do App (App Review) da Meta? |
|---|---|---|
| 1. Compartilhamento via Business Manager | Não | Não |
| 2. Login do Facebook (OAuth) | Não | Provavelmente sim, para `ads_read` em Acesso Avançado |

**Recomendação: use a opção 1** — é a que realmente resolve o bloqueio sem
depender de nenhuma aprovação da Meta. A opção 2 fica disponível como
alternativa, mas normalmente esbarra em Revisão do App antes de funcionar
para contas que não têm papel no seu App (um processo diferente da
verificação de desenvolvedor, mas que também pode ser recusado/demorado).

## 1. Criar/usar um app na Meta (uma vez, por você)

1. Acesse https://developers.facebook.com/apps e use (ou crie) um app do
   tipo "Business".
2. Dentro do app, adicione o produto **Marketing API** (e, se for usar a
   opção 2, também o produto **Facebook Login**).

## 2. Gerar o token de sistema (usado pelas opções 1 e pelo fallback global)

1. Vá em Configurações do App > Usuários do sistema (System Users) e crie
   um usuário do sistema (ou use um existente) no **seu** Business Manager.
2. Gere um token para esse usuário com a permissão **`ads_read`**.
3. Copie o token gerado para `FACEBOOK_ADS_ACCESS_TOKEN` no `.env`.

```
FACEBOOK_ADS_ACCESS_TOKEN=
FACEBOOK_ADS_AD_ACCOUNT_ID=
FACEBOOK_ADS_API_VERSION=v21.0
```

`FACEBOOK_ADS_AD_ACCOUNT_ID` é opcional — só serve como conta padrão para
instalações single-tenant/testes (ex.: sua própria conta, durante
desenvolvimento). Cada cliente real conecta a própria conta pelo WhatsApp,
como descrito abaixo, sem precisar dessa variável.

## Opção 1 — Compartilhamento via Business Manager (recomendado)

Fluxo do lado do cliente (ele faz isso sozinho, sem tocar em nada seu):

1. O cliente acessa o **Business Manager dele** (business.facebook.com) —
   não o seu.
2. Configurações do Negócio > Contas de anúncios > seleciona a conta dele.
3. "Adicionar parceiro" (ou "Atribuir parceiro") e informa o **ID do
   Business Manager** da sua empresa.
4. Você aceita a solicitação no seu próprio Business Manager
   (Configurações do Negócio > Solicitações).
5. A partir daí, o token de sistema que você já configurou
   (`FACEBOOK_ADS_ACCESS_TOKEN`) passa a enxergar a conta de anúncios dele
   também — nenhuma credencial nova é necessária.

Fluxo do lado do agente (pelo WhatsApp, com o cliente já autenticado como
usuário do agente):

1. O cliente pede algo como "conecta minha conta de anúncios do Facebook".
2. A IA chama `facebook_ads.list_ad_accounts` (usa o token de sistema) para
   mostrar as contas visíveis — inclusive a que acabou de ser compartilhada.
3. O cliente confirma qual é a dele; a IA chama
   `facebook_ads.set_ad_account` com o ID escolhido, que fica salvo
   (`core.models.Integration.external_account_id`) associado a esse
   usuário especificamente.
4. Dali em diante, toda consulta desse usuário (`list_campaigns`,
   `get_insights` etc.) usa automaticamente a conta dele — nunca a de
   outro cliente.

## Opção 2 — Login do Facebook (OAuth) por usuário

Alternativa quando o compartilhamento via Business Manager não é viável.
Requer configurar o produto **Facebook Login** no seu App:

1. No painel do App: Facebook Login > Configurações > adicione a URI de
   redirecionamento: `https://SEU_DOMINIO/api/oauth/facebook/callback`.
2. Copie o **ID do App** e a **Chave Secreta do App** para:

```
FACEBOOK_OAUTH_CLIENT_ID=
FACEBOOK_OAUTH_CLIENT_SECRET=
FACEBOOK_OAUTH_REDIRECT_URI=https://SEU_DOMINIO/api/oauth/facebook/callback
```

3. O cliente acessa `/api/oauth/facebook/start?whatsapp_number=SEU_NUMERO`
   (mesmo padrão do Google/Slack — ver GOOGLE.md/SLACK.md) e autoriza o
   escopo `ads_read` na própria conta.
4. O token dele é salvo por usuário (`core.models.Integration` +
   `integrations.models.OAuthToken`, criptografado em repouso — ver
   `core/crypto.py`).
5. Assim como na opção 1, depois de conectar ele ainda precisa escolher a
   conta com `facebook_ads.list_ad_accounts` + `facebook_ads.set_ad_account`,
   caso tenha mais de uma.

**Limitação real**: para o `ads_read` funcionar via OAuth com contas que
não têm papel no seu App, a Meta normalmente exige **Revisão do App (App
Review)** em Acesso Avançado — um processo de submissão separado da
verificação de conta de desenvolvedor, mas que também pode ser recusado ou
demorar. Isso é uma política da Meta, não uma limitação deste código.

**Renovação de token**: diferente do Google, a Meta não emite
`refresh_token` para tokens de usuário — o token de longa duração (~60
dias) só é renovável re-autenticando o usuário antes de expirar. Quando
expira, o agente informa honestamente que é preciso reconectar (nunca
finge sucesso) — ver `integrations/facebook_oauth/token_service.py`.

## 3. Ferramentas expostas à IA

- `facebook_ads.set_ad_account`: registra qual conta de anúncios este
  usuário quer consultar (ID com ou sem prefixo `act_`).
- `facebook_ads.list_ad_accounts`: lista as contas visíveis pelo token do
  usuário (OAuth) ou pelo token de sistema — usada para descobrir o ID
  antes de `set_ad_account`.
- `facebook_ads.list_campaigns`: lista campanhas da conta conectada (id,
  nome, status, objetivo, orçamento).
- `facebook_ads.get_campaign`: detalhes de uma campanha específica.
- `facebook_ads.get_insights`: métricas de desempenho da conta ou de uma
  campanha, em um período (`date_preset` como `last_7d`, `last_30d`,
  `this_month`, ou `since`/`until` explícitos).

Todas são operações de consulta (Nível 1, `RiskLevel.QUERY`) — executam
automaticamente, sem passar pelo fluxo de aprovação.

## 4. Ordem de resolução de credenciais (por usuário)

Ao executar qualquer operação, o `FacebookAdsAdapter` resolve credenciais
nesta ordem, por usuário:

1. Token OAuth próprio do usuário (Opção 2), se conectado.
2. Token de sistema (`FACEBOOK_ADS_ACCESS_TOKEN`) + conta registrada por
   esse usuário via `set_ad_account` (Opção 1).
3. Configuração global (`FACEBOOK_ADS_ACCESS_TOKEN` +
   `FACEBOOK_ADS_AD_ACCOUNT_ID`) — só usada se o usuário não tiver nada
   conectado; existe para instalações single-tenant e testes.

Se nenhuma das três resolver, a IA informa honestamente que não há conta
conectada — nunca inventa dados.

## 5. Limitações desta versão

- Somente leitura: não há operações de criação/edição/pausa de campanhas
  ou de gasto — isso exigiria um fluxo de aprovação dedicado (Nível 3,
  `RiskLevel.EXECUTION`) que não foi implementado nesta entrega.
- Um usuário conecta uma conta de anúncios por vez (`set_ad_account`
  substitui a anterior). Múltiplas contas simultâneas por usuário não são
  suportadas nesta versão.
