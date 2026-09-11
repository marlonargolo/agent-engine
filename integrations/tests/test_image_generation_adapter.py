"""Testes do ImageGenerationAdapter (§7, §31) — sem chamadas de rede reais."""
from integrations.base import ErrorCode
from integrations.image_generation.adapter import ImageGenerationAdapter
from integrations.image_generation.client import ImageGenerationAPIError


class _FakeImageClient:
    def __init__(self, image=None, error: ImageGenerationAPIError | None = None):
        self._image = image
        self._error = error
        self.calls: list[str] = []

    def generate(self, prompt: str, size: str = "1024x1024"):
        self.calls.append(prompt)
        if self._error:
            raise self._error
        return self._image


def test_health_check_not_configured_when_api_key_missing(settings):
    settings.OPENAI_API_KEY = ""
    adapter = ImageGenerationAdapter()
    result = adapter.health_check(user=None)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_execute_fails_honestly_when_not_configured(settings):
    settings.OPENAI_API_KEY = ""
    adapter = ImageGenerationAdapter()

    result = adapter.execute(user=None, operation="generate", parameters={"prompt": "um gato astronauta"})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_generate_missing_prompt_never_fakes_success(settings):
    settings.OPENAI_API_KEY = "sk-test"
    adapter = ImageGenerationAdapter(client=_FakeImageClient())

    result = adapter.execute(user=None, operation="generate", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_generate_success_returns_summary_and_attachment(settings):
    settings.OPENAI_API_KEY = "sk-test"
    client = _FakeImageClient(image=(b"fake-png-bytes", "image/png"))
    adapter = ImageGenerationAdapter(client=client)

    result = adapter.execute(user=None, operation="generate", parameters={"prompt": "um gato astronauta"})

    assert result.success is True
    # o resumo enviado de volta ao Claude nunca deve conter os bytes crus da imagem
    assert result.data == {"generated": True, "mime_type": "image/png", "size_bytes": len(b"fake-png-bytes")}
    assert "bytes" not in result.as_dict()["data"]
    # os bytes reais só existem no canal de anexos, fora de as_dict()
    assert result.attachments == [{"bytes": b"fake-png-bytes", "mime_type": "image/png", "caption": "um gato astronauta"}]
    assert client.calls == ["um gato astronauta"]


def test_generate_api_error_maps_to_external_service_error(settings):
    settings.OPENAI_API_KEY = "sk-test"
    client = _FakeImageClient(error=ImageGenerationAPIError("falha na API"))
    adapter = ImageGenerationAdapter(client=client)

    result = adapter.execute(user=None, operation="generate", parameters={"prompt": "um gato astronauta"})

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR


def test_execute_unsupported_operation(settings):
    settings.OPENAI_API_KEY = "sk-test"
    adapter = ImageGenerationAdapter(client=_FakeImageClient())

    result = adapter.execute(user=None, operation="edit", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_attachments_never_leak_into_as_dict_regardless_of_result():
    from integrations.base import ToolResult

    result = ToolResult.ok(
        source="image_generation", operation="generate",
        data={"generated": True}, attachments=[{"bytes": b"secret-pixels", "mime_type": "image/png"}],
    )
    assert "attachments" not in result.as_dict()
