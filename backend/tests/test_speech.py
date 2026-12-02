import httpx
import pytest

from app.services.ai.base import AiOutputInvalid, AiProviderError
from app.services.ai.speech import FakeSpeechProvider, OpenAIWhisperProvider


def _provider(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAIWhisperProvider(
        api_key="sk-test", base_url="https://stt.example/v1/", model="w-1", client=client, **kw
    )


def test_fake_provider_is_deterministic():
    t = FakeSpeechProvider().transcribe(audio=b"abc", content_type="audio/ogg", language="hi")
    assert t.text == "[fake transcript of 3 bytes of audio/ogg]" and t.language == "hi"


def test_whisper_request_shape_and_text_cleanup():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "  बिजली   नहीं है\n दो दिन से "})

    t = _provider(handler).transcribe(audio=b"OggS-data", content_type="audio/ogg", language="hi")
    assert t.text == "बिजली नहीं है दो दिन से" and t.language == "hi"
    assert seen["url"] == "https://stt.example/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert b'name="model"' in body and b"w-1" in body
    assert b'name="language"' in body and b'filename="audio.ogg"' in body and b"OggS-data" in body


def test_whisper_omits_language_when_unknown():
    seen = {}

    def handler(request):
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "x"})

    _provider(handler).transcribe(audio=b"a", content_type="audio/mpeg", language=None)
    assert b'name="language"' not in seen["body"] and b'filename="audio.mp3"' in seen["body"]


def test_whisper_http_errors_hide_details():
    for status in (400, 401, 413, 429, 500):
        with pytest.raises(AiProviderError) as exc:
            _provider(lambda r, s=status: httpx.Response(s, json={"error": "secret"})).transcribe(
                audio=b"a", content_type="audio/wav", language="hi"
            )
        assert "secret" not in str(exc.value)


def test_whisper_network_error():
    def boom(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(AiProviderError):
        _provider(boom).transcribe(audio=b"a", content_type="audio/wav", language="hi")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"nope": 1}),
        httpx.Response(200, json={"text": 5}),
        httpx.Response(200, json=["text"]),
    ],
)
def test_whisper_unusable_answers(response):
    with pytest.raises(AiOutputInvalid):
        _provider(lambda r: response).transcribe(
            audio=b"a", content_type="audio/wav", language="hi"
        )
