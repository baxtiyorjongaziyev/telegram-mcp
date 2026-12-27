"""Quiz polls carry a correct answer; rich (block) posts read as text."""

from types import SimpleNamespace

import pytest
from telethon.tl import types as t

from telegram_mcp.runtime import message_text
from telegram_mcp.tools import messages


class FakeClient:
    def __init__(self):
        self.requests = []

    async def __call__(self, request):
        self.requests.append(request)
        return SimpleNamespace()


@pytest.fixture
def client(monkeypatch):
    cl = FakeClient()

    async def fake_resolve(chat_id, cl_):
        return t.InputPeerChannel(channel_id=1, access_hash=1)

    async def fake_connected(*args, **kwargs):
        return None

    monkeypatch.setattr(messages, "get_client", lambda account=None: cl)
    monkeypatch.setattr(messages, "resolve_entity", fake_resolve)
    for name in ("ensure_connected", "_ensure_connected"):
        if hasattr(messages, name):
            monkeypatch.setattr(messages, name, fake_connected)
    return cl


async def _poll(**kwargs):
    return await messages.create_poll(
        chat_id=-1001, question="Q?", options=["a", "b", "c"], **kwargs
    )


@pytest.mark.asyncio
async def test_quiz_sends_correct_answer_and_explanation(client):
    result = await _poll(quiz_mode=True, correct_option=2, explanation="b is right")
    assert "successfully" in result
    media = client.requests[-1].media
    assert media.poll.quiz is True
    assert media.correct_answers == [1]
    assert media.solution == "b is right"


@pytest.mark.asyncio
async def test_quiz_without_correct_option_is_refused(client):
    result = await _poll(quiz_mode=True)
    assert "correct_option" in result
    assert client.requests == []


@pytest.mark.asyncio
async def test_plain_poll_has_no_correct_answer(client):
    await _poll()
    assert client.requests[-1].media.correct_answers is None


def test_rich_post_reads_as_text():
    rich = t.RichMessage(
        blocks=[
            t.PageBlockHeading2(text=t.TextBold(text=t.TextPlain("Title"))),
            t.PageBlockParagraph(
                text=t.TextConcat(texts=[t.TextPlain("one "), t.TextPlain("two")])
            ),
        ],
        photos=[],
        documents=[],
    )
    assert message_text(SimpleNamespace(message="", rich_message=rich)) == "Title\n\none two"
    assert message_text(SimpleNamespace(message="plain", rich_message=None)) == "plain"
    assert message_text(SimpleNamespace(message=None)) == ""
