# Facebook Ads (Meta Marketing API) — Configuração

Integração real via **Meta Marketing API**, somente leitura: a IA consulta
campanhas e métricas de desempenho (gasto, impressões, cliques, CTR, CPC,
CPM, alcance, conversões) da conta de anúncios configurada. Não cria,
edita, pausa nem exclui campanhas nesta versão.

Autenticação por **token estático de usuário do sistema** (mesmo padrão do
WhatsAppAdapter), não por OAuth por usuário — o agente opera sobre a conta
de anúncios da própria empresa, não sobre contas de terceiros.

## 1. Criar/usar um app na Meta

1. Acesse https://developers.facebook.com/apps e use (ou crie) um app do
   tipo "Business".
2. Dentro do app, adicione o produto **Marketing API**.

## 2. Gerar um token de acesso permanente

1. Vá em Configurações do App > Usuários do sistema (System Users) e crie
   um usuário do sistema (ou use um existente).
2. Gere um novo token para esse usuário com a permissão **`ads_read`**
   (o mínimo necessário para consultar campanhas e insights).
3. Associe o usuário do sistema à conta de anúncios que ele deve consultar
   (Configurações do Negócio > Contas de anúncios > Atribuir usuário do
   sistema).
4. Copie o token gerado para `FACEBOOK_ADS_ACCESS_TOKEN` no `.env`.

## 3. Obter o ID da conta de anúncios

No Gerenciador de Anúncios (business.facebook.com/adsmanager), o ID da
conta aparece no topo da página, geralmente no formato `act_1234567890`.
Em `FACEBOOK_ADS_AD_ACCOUNT_ID` você pode informar com ou sem o prefixo
`act_` — o adapter normaliza automaticamente.

## 4. Variáveis de ambiente

```
FACEBOOK_ADS_ACCESS_TOKEN=
FACEBOOK_ADS_AD_ACCOUNT_ID=
FACEBOOK_ADS_API_VERSION=v21.0
```

## 5. Ferramentas expostas à IA

- `facebook_ads.list_campaigns`: lista campanhas da conta (id, nome,
  status, objetivo, orçamento).
- `facebook_ads.get_campaign`: detalhes de uma campanha específica.
- `facebook_ads.get_insights`: métricas de desempenho da conta ou de uma
  campanha, em um período (`date_preset` como `last_7d`, `last_30d`,
  `this_month`, ou `since`/`until` explícitos).
- `facebook_ads.list_ad_accounts`: lista as contas de anúncios acessíveis
  pelo token configurado (útil para conferir permissões).

Todas são operações de consulta (Nível 1, `RiskLevel.QUERY`) — executam
automaticamente, sem passar pelo fluxo de aprovação.

## 6. Limitações desta versão

- Somente leitura: não há operações de criação/edição/pausa de campanhas
  ou de gasto — isso exigiria um fluxo de aprovação dedicado (Nível 3,
  `RiskLevel.EXECUTION`) que não foi implementado nesta entrega.
- Uma única conta de anúncios por instalação (`FACEBOOK_ADS_AD_ACCOUNT_ID`).
  Múltiplas contas por usuário não são suportadas nesta versão.
