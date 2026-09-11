# Integrações — status e escopo

## Obrigatórias (implementadas com API real)

| Integração | Status | API usada |
|---|---|---|
| WhatsApp Business Cloud API | **REAL** | Graph API oficial da Meta |
| Google Calendar | **REAL** | Calendar API v3 |
| Gmail | **REAL** | Gmail API v1 |
| Slack | **REAL** | Slack Web API (user token) |
| Facebook Ads | **REAL** | Meta Marketing API (leitura de campanhas e insights) |
| OpenAI | **REAL** | Chat Completions + function calling; transcrição de áudio (Whisper) e geração de imagens |
| Anthropic | **REAL** | Messages API + tool use + busca na internet (tool nativa `web_search`, server-side) |

"REAL" aqui significa: o código faz chamadas HTTP reais para o endpoint
oficial documentado, com parsing real da resposta. Não significa que foi
validado com tráfego de produção neste ambiente — ver `README.md` /
relatório de entrega para a distinção entre "implementado" e "testado
externamente".

## Condicionadas à disponibilidade oficial

### Lovable

**Status: `NOT_SUPPORTED`** (ver `LOVABLE_INTEGRATION_STATUS` no `.env`).

Investigação feita (§15/§22 da especificação): a Lovable expõe conectores,
APIs e suporte a MCP para **integrar serviços externos às aplicações que
você constrói na Lovable** (ex.: seu app Lovable falando com Stripe,
Supabase, etc.) — não uma API pública para ler o **histórico de conversas
do editor da própria plataforma Lovable** por fora dela. Não existe hoje
um endpoint oficial documentado que permita a este agente consultar "o que
foi discutido em tal projeto Lovable" via API.

Por isso:
- **Não foi implementado** nenhum client de scraping, automação de
  navegador ou engenharia reversa de endpoint não documentado.
- `LovableAdapter` não foi criado nesta entrega, porque não há operação
  oficial real para implementar — criar um adapter vazio só para existir
  violaria a regra de "não simular funcionalidade".
- Se no futuro a Lovable publicar uma API/MCP que exponha esse dado,
  adicionar o adapter é um trabalho isolado (implementa `IntegrationAdapter`,
  registra no `ToolRegistry`) que não exige alterar o Agent Engine.

### Claude Code

**Status: `NOT_SUPPORTED_BY_OFFICIAL_API`**

Claude Code (a ferramenta de linha de comando/IDE) é distinto da API de
Messages da Anthropic (usada pelo `ClaudeProvider` para raciocínio/tool
calling). Não existe uma API oficial documentada para ler histórico de
sessões, projetos ou conversas do Claude Code a partir de uma aplicação
externa. Nenhuma tentativa foi feita de acessar esses dados por vias não
documentadas.

Se a Anthropic publicar tal API no futuro, uma integração pode ser
adicionada seguindo o mesmo padrão `IntegrationAdapter`.

## Padrão de extensão

Qualquer integração futura (Google Drive, Notion, outro CRM) segue:

```
Nova ferramenta → implementa IntegrationAdapter → registra no ToolRegistry
(integrations/apps.py::ready()) → pronta para o Agent Engine usar
```

Nenhuma integração nova exige alterar `agent/engine.py`.
