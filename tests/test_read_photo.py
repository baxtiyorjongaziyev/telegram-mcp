"""A Telegram photo is readable as MCP image content without filesystem access."""

import base64
from types import SimpleNamespace

import pytest
from mcp.types import ImageContent
from telethon.tl import types

from telegram_mcp.tools import media

# A small byte sample exercising supported format sniffing, not a real customer image.
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 32 + b"\xff\xd9"


class DummyClient:
    def __init__(self, msg, payload=JPEG):
        self.msg = msg
        self.payload = payload
        self.downloads = 0

    async def get_messages(self, entity, ids):
        assert entity == "test-group" and ids == 108
        return self.msg

    async def download_media(self, msg, file):
        self.downloads += 1
        assert msg is self.msg and not isinstance(file, (str, bytes))
        file.write(self.payload)
        return file


@pytest.fixture
def setup(monkeypatch):
    def make(msg=None, payload=JPEG, protected_chat=False):
        if msg is None:
            msg = SimpleNamespace(media=types.MessageMediaPhoto(), noforwards=False)
        cl = DummyClient(msg, payload)
        monkeypatch.setattr(media, "get_client", lambda account=None: cl)
        monkeypatch.setattr(media, "is_multi_mode", lambda: False)

        async def resolve(chat_id, client):
            assert chat_id == -1001234567890 and client is cl
            if protected_chat:
                return SimpleNamespace(noforwards=True)
            return "test-group"

        monkeypatch.setattr(media, "resolve_entity", resolve)

        async def deny_roots(*args, **kwargs):
            raise AssertionError("A read-only photo must not access filesystem roots")

        monkeypatch.setattr(media, "_ensure_allowed_roots", deny_roots)
        return cl

    return make


@pytest.mark.asyncio
async def test_read_photo_returns_inline_image(setup):
    setup()
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert isinstance(result, ImageContent)
    assert result.mimeType == "image/jpeg"
    assert base64.b64decode(result.data) == JPEG


@pytest.mark.asyncio
async def test_protected_photo_not_downloaded(setup):
    cl = setup(SimpleNamespace(media=types.MessageMediaPhoto(), noforwards=True))
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert isinstance(result, str) and "protected" in result.lower()
    assert cl.downloads == 0


@pytest.mark.asyncio
async def test_rejects_non_photo(setup):
    cl = setup(SimpleNamespace(media=types.MessageMediaDocument(), noforwards=False))
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert isinstance(result, str) and "photo" in result.lower()
    assert cl.downloads == 0


@pytest.mark.asyncio
async def test_rejects_unknown_image_data(setup):
    setup(payload=b"<svg>injected markup</svg>")
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert isinstance(result, str) and "format" in result.lower()


@pytest.mark.asyncio
async def test_rejects_over_limit_stream(setup, monkeypatch):
    monkeypatch.setattr(media, "_MAX_INLINE_PHOTO_BYTES", 10, raising=False)
    setup()
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert isinstance(result, str) and "large" in result.lower()


@pytest.mark.asyncio
async def test_mcp_tool_returns_unstructured_image_block(setup):
    setup()
    blocks = await media.mcp.call_tool(
        "read_photo", {"chat_id": -1001234567890, "message_id": 108}
    )
    assert isinstance(blocks, list) and len(blocks) == 1
    assert isinstance(blocks[0], ImageContent)
    assert base64.b64decode(blocks[0].data) == JPEG
    assert media.mcp._tool_manager.get_tool("read_photo").annotations.readOnlyHint


@pytest.mark.asyncio
async def test_protected_chat_not_downloaded(setup):
    cl = setup(protected_chat=True)
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert "protected" in result.lower() and cl.downloads == 0


@pytest.mark.asyncio
async def test_disappearing_photo_not_downloaded(setup):
    cl = setup(SimpleNamespace(media=types.MessageMediaPhoto(ttl_seconds=5), noforwards=False))
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert "disappearing" in result.lower() and cl.downloads == 0


@pytest.mark.asyncio
async def test_existing_download_error_passes_exception_not_tool_name(setup, monkeypatch):
    setup()
    error = RuntimeError("synthetic download failure")

    async def fail(*args, **kwargs):
        raise error

    def format_error(function_name, exception, **kwargs):
        assert function_name == "download_media" and exception is error
        return "safe error"

    monkeypatch.setattr(media, "resolve_entity", fail)
    monkeypatch.setattr(media, "log_and_format_error", format_error)
    assert await media.download_media(chat_id=-1001234567890, message_id=108) == "safe error"


@pytest.mark.asyncio
async def test_image_is_intended_for_assistant_analysis(setup):
    setup()
    result = await media.read_photo(chat_id=-1001234567890, message_id=108)
    assert "assistant" in result.annotations.audience
