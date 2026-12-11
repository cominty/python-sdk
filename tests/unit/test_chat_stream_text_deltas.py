from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import httpx
import pytest
import respx

from cominty_sdk import AsyncCominty, LiveReply, events

MakeThread = Callable[..., dict[str, Any]]
MakeMessage = Callable[..., dict[str, Any]]
MakeEvent = Callable[..., dict[str, Any]]
Jsonl = Callable[..., str]
Delta = Callable[[int, str], events.AnyEvent]


def _stream_path(message_id: str) -> str:
    return f"/chat/messages/{message_id}/stream"


@pytest.fixture
def delta(make_event: MakeEvent) -> Delta:
    def _delta(correlation_id: int, text: str) -> events.AnyEvent:
        return events.parse_event(
            make_event(
                "text_delta",
                correlation_id=correlation_id,
                status="running",
                data={"text": text},
            )
        )

    return _delta


@pytest.fixture
def llm(make_event: MakeEvent) -> Callable[[int, str], events.AnyEvent]:
    def _llm(correlation_id: int, status: str) -> events.AnyEvent:
        return events.parse_event(
            make_event(
                "llm",
                correlation_id=correlation_id,
                status=status,
                data={"description": "Reasoning", "model": "Opus"},
            )
        )

    return _llm


# --------------------------------------------------------------------------- #
# The query parameter
# --------------------------------------------------------------------------- #
async def test_stream_sends_no_query_param_by_default(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(make_message(id=ids.assistant_msg, role="assistant", content="final"))
    route = mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(200, text=body)
    )

    await client.chat.stream(UUID(ids.assistant_msg)).result()

    assert "text_deltas" not in route.calls.last.request.url.params


async def test_stream_sends_text_deltas_param_when_on(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(make_message(id=ids.assistant_msg, role="assistant", content="final"))
    route = mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(200, text=body)
    )

    await client.chat.stream(UUID(ids.assistant_msg), text_deltas=True).result()

    assert route.calls.last.request.url.params["text_deltas"] == "true"


async def test_start_passes_text_deltas_to_the_run(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_thread: MakeThread,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    mock_api.post("/chat").mock(return_value=httpx.Response(200, json=make_thread()))
    route = mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(
            200,
            text=jsonl(make_message(id=ids.assistant_msg, role="assistant", content="x")),
        )
    )

    run = await client.chat.start(agent_id="agt_1", message="hi", text_deltas=True)
    await run.result()

    assert route.calls.last.request.url.params["text_deltas"] == "true"


async def test_send_passes_text_deltas_to_the_run(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    mock_api.post(f"/chat/{ids.thread}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ids.assistant_msg, role="assistant", live=True)
        )
    )
    route = mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(
            200,
            text=jsonl(make_message(id=ids.assistant_msg, role="assistant", content="x")),
        )
    )

    run = await client.chat.send(ids.thread, message="again", agent_id="agt_1", text_deltas=True)
    await run.result()

    assert route.calls.last.request.url.params["text_deltas"] == "true"


async def test_stream_last_event_id_sends_header(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(make_message(id=ids.assistant_msg, role="assistant", content="final"))
    route = mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(200, text=body)
    )

    await client.chat.stream(ids.assistant_msg, last_event_id="1782676050530-0").result()

    assert route.calls.last.request.headers["last-event-id"] == "1782676050530-0"


# --------------------------------------------------------------------------- #
# The event
# --------------------------------------------------------------------------- #
async def test_text_delta_is_parsed_as_a_known_event(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(
        make_event("text_delta", correlation_id=3, status="running", data={"text": "Hel"}),
        make_message(id=ids.assistant_msg, role="assistant", content="Hello"),
    )
    mock_api.get(_stream_path(ids.assistant_msg)).mock(return_value=httpx.Response(200, text=body))

    collected = [e async for e in client.chat.stream(ids.assistant_msg, text_deltas=True)]

    assert len(collected) == 1
    assert isinstance(collected[0], events.TextDelta)
    assert collected[0].data.text == "Hel"
    assert collected[0].correlation_id == 3


# --------------------------------------------------------------------------- #
# LiveReply
# --------------------------------------------------------------------------- #
def test_live_reply_is_empty_before_any_delta() -> None:
    assert LiveReply().text == ""


def test_live_reply_joins_deltas_of_one_call(delta: Delta) -> None:
    reply = LiveReply()

    reply.apply(delta(1, "Hel"))
    reply.apply(delta(1, "lo"))

    assert reply.text == "Hello"


def test_live_reply_starts_over_on_a_new_call(delta: Delta) -> None:
    reply = LiveReply()
    reply.apply(delta(1, "first"))

    reply.apply(delta(2, "second"))

    assert reply.text == "second"


def test_live_reply_drops_the_delta_of_an_older_call(delta: Delta) -> None:
    reply = LiveReply()
    reply.apply(delta(2, "new"))

    reply.apply(delta(1, "old"))

    assert reply.text == "new"


def test_live_reply_clears_on_intermediary_update(delta: Delta, make_event: MakeEvent) -> None:
    reply = LiveReply()
    reply.apply(delta(1, "draft"))

    reply.apply(
        events.parse_event(
            make_event("intermediary_update", correlation_id=1, data={"message": "working"})
        )
    )

    assert reply.text == ""


def test_live_reply_clears_on_a_failed_llm_call(
    delta: Delta, llm: Callable[[int, str], events.AnyEvent]
) -> None:
    reply = LiveReply()
    reply.apply(delta(1, "lost"))

    reply.apply(llm(1, "error"))

    assert reply.text == ""


def test_live_reply_drops_a_delta_after_its_call_closed(
    delta: Delta, llm: Callable[[int, str], events.AnyEvent]
) -> None:
    reply = LiveReply()
    reply.apply(delta(1, "lost"))
    reply.apply(llm(1, "error"))

    reply.apply(delta(1, "late"))

    assert reply.text == ""


def test_live_reply_ignores_an_older_closing_event(
    delta: Delta, llm: Callable[[int, str], events.AnyEvent]
) -> None:
    reply = LiveReply()
    reply.apply(delta(2, "kept"))

    reply.apply(llm(1, "error"))

    assert reply.text == "kept"


def test_live_reply_ignores_other_events(
    delta: Delta, llm: Callable[[int, str], events.AnyEvent]
) -> None:
    reply = LiveReply()
    reply.apply(delta(1, "kept"))

    reply.apply(llm(1, "success"))
    reply.apply(llm(1, "running"))

    assert reply.text == "kept"
