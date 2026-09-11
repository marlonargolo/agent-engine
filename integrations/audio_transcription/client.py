"""
Cliente fino para transcrição de áudio via API de voz da OpenAI (Whisper).

Este módulo NÃO conhece regras de negócio do agente — apenas encapsula a
chamada ao SDK oficial `openai`. O TranscriptionAdapter (adapter.py) é quem
traduz isso para o contrato IntegrationAdapter/ToolResult.

Documentação oficial usada:
  https://platform.openai.com/docs/api-reference/audio/createTranscription
"""
from __future__ import annotations

import io

from openai import OpenAI


class TranscriptionAPIError(Exception):
    pass


class WhisperClient:
    def __init__(self, api_key: str, model: str) -> None:
        self._client = OpenAI(api_key=api_key)
        self._model = model

    def transcribe(self, audio_bytes: bytes, filename: str) -> str:
        audio_file = io.BytesIO(audio_bytes)
        audio_file.name = filename
        try:
            response = self._client.audio.transcriptions.create(model=self._model, file=audio_file)
        except Exception as exc:  # noqa: BLE001 — mapeia qualquer falha do SDK da OpenAI (§31)
            raise TranscriptionAPIError(str(exc)) from exc
        return response.text
