"""Testes do TranscriptionAdapter (§12, §31) — sem chamadas de rede reais."""
from integrations.audio_transcription.adapter import TranscriptionAdapter
from integrations.audio_transcription.client import TranscriptionAPIError
from integrations.base import ErrorCode


class _FakeWhisperClient:
    def __init__(self, text: str | None = None, error: TranscriptionAPIError | None = None):
        self._text = text
        self._error = error
        self.calls: list[tuple[bytes, str]] = []

    def transcribe(self, audio_bytes: bytes, filename: str) -> str:
        self.calls.append((audio_bytes, filename))
        if self._error:
            raise self._error
        return self._text


def test_health_check_not_configured_when_api_key_missing(settings):
    settings.OPENAI_API_KEY = ""
    adapter = TranscriptionAdapter()
    result = adapter.health_check(user=None)
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED


def test_execute_fails_honestly_when_not_configured(settings):
    settings.OPENAI_API_KEY = ""
    adapter = TranscriptionAdapter()

    result = adapter.execute(user=None, operation="transcribe", parameters={"audio_bytes": b"abc", "mime_type": "audio/ogg"})

    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_transcribe_success_returns_text(settings):
    settings.OPENAI_API_KEY = "sk-test"
    client = _FakeWhisperClient(text="oi, tudo bem?")
    adapter = TranscriptionAdapter(client=client)

    result = adapter.execute(user=None, operation="transcribe", parameters={"audio_bytes": b"abc", "mime_type": "audio/ogg"})

    assert result.success is True
    assert result.data["text"] == "oi, tudo bem?"
    assert client.calls == [(b"abc", "audio.ogg")]


def test_transcribe_picks_filename_extension_from_mime_type(settings):
    settings.OPENAI_API_KEY = "sk-test"
    client = _FakeWhisperClient(text="ok")
    adapter = TranscriptionAdapter(client=client)

    adapter.execute(user=None, operation="transcribe", parameters={"audio_bytes": b"abc", "mime_type": "audio/mpeg"})

    assert client.calls == [(b"abc", "audio.mp3")]


def test_transcribe_missing_audio_bytes_never_fakes_success(settings):
    settings.OPENAI_API_KEY = "sk-test"
    adapter = TranscriptionAdapter(client=_FakeWhisperClient())

    result = adapter.execute(user=None, operation="transcribe", parameters={"mime_type": "audio/ogg"})

    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_transcribe_api_error_maps_to_external_service_error(settings):
    settings.OPENAI_API_KEY = "sk-test"
    client = _FakeWhisperClient(error=TranscriptionAPIError("falha na API"))
    adapter = TranscriptionAdapter(client=client)

    result = adapter.execute(user=None, operation="transcribe", parameters={"audio_bytes": b"abc", "mime_type": "audio/ogg"})

    assert result.success is False
    assert result.error.code == ErrorCode.EXTERNAL_SERVICE_ERROR


def test_execute_unsupported_operation(settings):
    settings.OPENAI_API_KEY = "sk-test"
    adapter = TranscriptionAdapter(client=_FakeWhisperClient())

    result = adapter.execute(user=None, operation="delete", parameters={})

    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED
