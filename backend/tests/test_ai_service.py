import pytest

from app.services import ai_service


class _FakeMessage:
    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.stop_reason = stop_reason
        self.content = [_FakeTextBlock(text)]


class _FakeTextBlock:
    type = "text"

    def __init__(self, text: str):
        self.text = text


class _FakeStream:
    def __init__(self, chunks: list[str], stop_reason: str = "end_turn"):
        self._chunks = chunks
        self._stop_reason = stop_reason

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def _text_stream(self):
        for chunk in self._chunks:
            yield chunk

    @property
    def text_stream(self):
        return self._text_stream()

    async def get_final_message(self):
        return _FakeMessage("".join(self._chunks), self._stop_reason)


def _patch_stream(monkeypatch, fake_stream):
    monkeypatch.setattr(ai_service._client.messages, "stream", lambda **kwargs: fake_stream)


def test_parse_result_success():
    result = ai_service._parse_result('{"recommendations": [{"ticker": "AAPL"}]}')
    assert result["recommendations"] == [{"ticker": "AAPL"}]


def test_parse_result_invalid_json_raises():
    with pytest.raises(ValueError):
        ai_service._parse_result("이건 JSON이 아닙니다")


def test_parse_result_wrong_shape_raises():
    with pytest.raises(ValueError):
        ai_service._parse_result('{"recommendations": "not-a-list"}')


async def test_generate_recommendations_stream_success(monkeypatch):
    chunks = [
        '{"recommendations":[{"ticker":"AAPL",',
        '"asset_name":"Apple","action":"BUY","category":"매수",',
        '"reason":"r","suggested_date":"2026-07-10","priority":"HIGH"}]}',
    ]
    _patch_stream(monkeypatch, _FakeStream(chunks))

    events = []

    async def send(event):
        events.append(event)

    result = await ai_service.generate_recommendations_stream([], send)

    assert result["recommendations"][0]["ticker"] == "AAPL"
    assert any(e["type"] == "progress" for e in events)


async def test_generate_recommendations_stream_refusal_raises(monkeypatch):
    _patch_stream(monkeypatch, _FakeStream(['{"recommendations": []}'], stop_reason="refusal"))

    async def send(event):
        pass

    with pytest.raises(RuntimeError, match="정책상 거부됨"):
        await ai_service.generate_recommendations_stream([], send)


async def test_generate_recommendations_stream_api_error_propagates(monkeypatch):
    import anthropic as anthropic_module

    def raise_error(**kwargs):
        raise anthropic_module.APIConnectionError(request=None)

    monkeypatch.setattr(ai_service._client.messages, "stream", raise_error)

    async def send(event):
        pass

    with pytest.raises(anthropic_module.APIConnectionError):
        await ai_service.generate_recommendations_stream([], send)


async def test_generate_recommendations_wraps_stream(monkeypatch):
    _patch_stream(monkeypatch, _FakeStream(['{"recommendations": [{"ticker": "NVDA"}]}']))

    result = await ai_service.generate_recommendations([])

    assert result["recommendations"][0]["ticker"] == "NVDA"
