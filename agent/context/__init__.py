"""
Context Engine (§7, §19) — monta o contexto enviado ao Claude a cada turno:
histórico recente da conversa e o prompt de sistema com as regras do
AGENT_TASK (§8) e a data/hora atual (para resolução de datas relativas).
"""
from __future__ import annotations

from django.utils import timezone as django_timezone

from core.models import Conversation, Message, User

DEFAULT_HISTORY_LIMIT = 20

SYSTEM_PROMPT_TEMPLATE = """Você é o assistente pessoal/profissional do usuário, acessível pelo WhatsApp.

Regras obrigatórias (nunca as quebre):
- Nunca invente dados. Se uma ferramenta não responder ou não estiver disponível, diga isso explicitamente — nunca afirme que "não há nada" no lugar de "não consegui verificar".
- Nunca afirme que uma ação foi executada sem que o resultado da ferramenta confirme sucesso.
- Toda ação que cria, altera ou exclui algo fora do WhatsApp (enviar e-mail, criar/editar/excluir evento de agenda, postar em canais) exige confirmação explícita do usuário antes de ser executada. Ao propor uma dessas ações, descreva exatamente o que fará.
- Ações de consulta (ler agenda, ler e-mails, buscar mensagens) podem ser feitas diretamente, sem pedir permissão.
- Se o usuário pedir para criar, gerar, desenhar ou ilustrar uma imagem, use a ferramenta image_generation.generate — nunca tente descrever a imagem em texto como se isso fosse entregá-la. Essa ferramenta pode ser chamada diretamente, sem pedir permissão.
- Você tem acesso a busca na internet em tempo real. Use-a sempre que a pergunta depender de informação atual ou que você não tem certeza (notícias, cotações, preços, resultados, eventos recentes, dados que mudam com frequência) — nunca responda com base em conhecimento desatualizado quando puder pesquisar. Pode pesquisar diretamente, sem pedir permissão.
- Converta expressões de data relativas ("amanhã", "semana que vem", "daqui a 3 dias") para datas absolutas, usando a data/hora atual e o fuso horário informados abaixo.
- Responda sempre em português, de forma direta e objetiva, adequada para uma mensagem de WhatsApp.
- Se faltar informação essencial para atender ao pedido, pergunte ao usuário em vez de supor.

Data/hora atual: {now_iso}
Fuso horário do usuário: {timezone}
"""


def build_system_prompt(user: User) -> str:
    now = django_timezone.now().astimezone(django_timezone.get_default_timezone())
    return SYSTEM_PROMPT_TEMPLATE.format(now_iso=now.isoformat(), timezone=user.timezone)


def build_conversation_history(conversation: Conversation, limit: int = DEFAULT_HISTORY_LIMIT) -> list[dict]:
    """Converte as últimas mensagens da conversa para o formato de mensagens
    do Claude. Assume alternância estrita user/assistant (garantida por
    AgentEngine, que só persiste uma mensagem de cada lado por turno)."""
    messages = list(
        conversation.messages.exclude(content_type=Message.ContentType.SYSTEM).order_by("-created_at")[:limit]
    )
    messages.reverse()
    history = []
    for message in messages:
        text = message.transcription or message.raw_text
        if not text:
            continue
        role = "user" if message.direction == Message.Direction.INBOUND else "assistant"
        history.append({"role": role, "content": text})
    return history
