"""
Message Normalizer (§11) — extrai as mensagens recebidas do payload bruto
do webhook da Cloud API, independente de detalhes de "entry"/"changes".
"""
from __future__ import annotations

from typing import Iterator


def iter_inbound_messages(payload: dict) -> Iterator[tuple[str, str, dict]]:
    """Itera sobre (wa_id, nome_do_contato, mensagem) para cada mensagem
    recebida no payload. Ignora eventos de status (delivered/read)."""
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            messages = value.get("messages")
            if not messages:
                continue
            contacts = {
                contact.get("wa_id"): contact.get("profile", {}).get("name", "")
                for contact in value.get("contacts", [])
            }
            for message in messages:
                wa_id = message.get("from")
                yield wa_id, contacts.get(wa_id, ""), message
