"""
Cliente fino para geração de imagens via API de imagens da OpenAI.

Este módulo NÃO conhece regras de negócio do agente — apenas encapsula a
chamada ao SDK oficial `openai`. O ImageGenerationAdapter (adapter.py) é
quem traduz isso para o contrato IntegrationAdapter/ToolResult.

Documentação oficial usada:
  https://platform.openai.com/docs/api-reference/images/create
"""
from __future__ import annotations

import base64

import requests
from openai import OpenAI


class ImageGenerationAPIError(Exception):
    pass


class ImageGenerationClient:
    def __init__(self, api_key: str, model: str) -> None:
        self._client = OpenAI(api_key=api_key)
        self._model = model

    def generate(self, prompt: str, size: str = "1024x1024") -> tuple[bytes, str]:
        try:
            response = self._client.images.generate(model=self._model, prompt=prompt, size=size, n=1)
        except Exception as exc:  # noqa: BLE001 — mapeia qualquer falha do SDK da OpenAI (§31)
            raise ImageGenerationAPIError(str(exc)) from exc

        if not response.data:
            raise ImageGenerationAPIError("Resposta da API de geração de imagem veio sem dados.")

        image_data = response.data[0]
        b64_json = getattr(image_data, "b64_json", None)
        if b64_json:
            return base64.b64decode(b64_json), "image/png"

        url = getattr(image_data, "url", None)
        if url:
            try:
                download = requests.get(url, timeout=30)
                download.raise_for_status()
            except requests.RequestException as exc:
                raise ImageGenerationAPIError(f"Falha ao baixar imagem gerada: {exc}") from exc
            content_type = download.headers.get("Content-Type", "image/png").split(";")[0].strip()
            return download.content, content_type

        raise ImageGenerationAPIError("Resposta da API de geração de imagem não trouxe 'b64_json' nem 'url'.")
