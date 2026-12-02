from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import httpx
import respx

from cominty_sdk import AsyncCominty, events

MakeMessage = Callable[..., dict[str, Any]]
MakeThread = Callable[..., dict[str, Any]]
MakeEvent = Callable[..., dict[str, Any]]
Jsonl = Callable[..., str]

# Shapes exactly as they were before ENG-1154.
_OLD_COST = {
    "failed": False,
    "input_tokens": 10,
    "cached_tokens": 4,
    "output_tokens": 5,
    "input_cost": "0.001",
    "output_cost": "0.002",
    "total": "0.003",
}


def _old_message(make_message: MakeMessage, *, id: str, role: str, content: str) -> dict[str, Any]:
    message = make_message(id=id, role=role, content=content)
    del message["duration_ms"]
    del message["cost"]
    return message


async def test_message_without_duration_and_cost_still_parses(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    make_message: MakeMessage,
    make_thread: MakeThread,
    ids: SimpleNamespace,
) -> None:
    thread = make_thread(
        messages=[
            _old_message(make_message, id=ids.user_msg, role="user", content="hi"),
            _old_message(make_message, id=ids.assistant_msg, role="assistant", content="old"),
        ]
    )
    mock_api.get(f"/chat/{ids.thread}").mock(return_value=httpx.Response(200, json=thread))

    loaded = await client.threads.get(ids.thread)

    assert [m.content for m in loaded.messages] == ["hi", "old"]
    assert all(m.duration_ms is None and m.cost is None for m in loaded.messages)


async def test_mixed_thread_parses_old_and_new_messages(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    make_message: MakeMessage,
    make_thread: MakeThread,
    ids: SimpleNamespace,
) -> None:
    old_events = [{"name": "llm", "status": "success", "data": {"description": "x"}}]
    old = _old_message(make_message, id=ids.user_msg, role="assistant", content="old")
    old["events"] = old_events
    new = make_message(
        id=ids.assistant_msg,
        role="assistant",
        content="new",
        duration_ms=10,
        cost={"total": "0.01"},
    )
    mock_api.get(f"/chat/{ids.thread}").mock(
        return_value=httpx.Response(200, json=make_thread(messages=[old, new]))
    )

    loaded = await client.threads.get(ids.thread)

    assert loaded.messages[0].events == old_events
    assert loaded.messages[0].cost is None
    assert loaded.messages[1].cost is not None
    assert loaded.messages[1].cost.total == Decimal("0.01")


async def test_message_cost_without_cache_write_tokens_is_none(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    make_message: MakeMessage,
    make_thread: MakeThread,
    ids: SimpleNamespace,
) -> None:
    cost = {
        "input_tokens": 10,
        "cache_read_tokens": 4,
        "cache_write_tokens": None,
        "input_cost": "0.001",
        "output_tokens": 5,
        "output_cost": "0.002",
        "extra_cost": None,
        "total": "0.003",
        "a_field_added_later": "ignored",
    }
    thread = make_thread(
        messages=[
            make_message(
                id=ids.assistant_msg, role="assistant", content="x", duration_ms=1, cost=cost
            )
        ]
    )
    mock_api.get(f"/chat/{ids.thread}").mock(return_value=httpx.Response(200, json=thread))

    loaded = await client.threads.get(ids.thread)

    message_cost = loaded.messages[0].cost
    assert message_cost is not None
    assert message_cost.cache_write_tokens is None
    assert message_cost.total == Decimal("0.003")


async def test_events_written_before_the_feature_still_parse(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(
        make_event(
            "llm",
            correlation_id=1,
            data={"description": "thinking", "model": "Opus"},
        ),
        make_event(
            "intermediary_update",
            correlation_id=2,
            data={"message": "let me check"},
        ),
        make_event(
            "tool_call",
            correlation_id=3,
            status="running",
            data={"name": "web", "description": "search"},
        ),
        make_event(
            "tool_call",
            correlation_id=3,
            status="success",
            data={"name": "web", "description": "search", "message": "web run succeeded"},
        ),
        make_event(
            "tool_call",
            correlation_id=4,
            status="error",
            data={"name": "web", "description": "search", "error": "ValueError: boom"},
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )
    mock_api.get(f"/chat/messages/{ids.assistant_msg}/stream").mock(
        return_value=httpx.Response(200, text=body)
    )

    collected = [e async for e in client.chat.stream(UUID(ids.assistant_msg))]

    llm, update, running, success, error = collected
    assert isinstance(llm, events.LlmStep)
    assert llm.data.truncated is False
    assert llm.data.cost is None
    assert isinstance(update, events.IntermediaryUpdate)
    assert update.data.truncated is False
    assert isinstance(running, events.ToolCall)
    assert running.data.arguments is None
    assert running.data.meta_arguments is None
    assert running.data.truncated is False
    assert isinstance(success, events.ToolCall)
    assert success.data.message == "web run succeeded"
    assert success.data.cost is None
    assert isinstance(error, events.ToolCall)
    assert error.data.error == "ValueError: boom"


async def test_result_from_an_older_worker_still_parses(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    body = jsonl(
        make_event(
            "result",
            data={
                "reply": "old",
                "files": [],
                "questions": [],
                "metadata": None,
                "cost": {**_OLD_COST, "a_field_added_later": 1},
                "another_field_added_later": True,
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )
    mock_api.get(f"/chat/messages/{ids.assistant_msg}/stream").mock(
        return_value=httpx.Response(200, text=body)
    )

    collected = [e async for e in client.chat.stream(UUID(ids.assistant_msg))]

    result = collected[0]
    assert isinstance(result, events.Result)
    assert result.data.duration_ms is None
    cost = result.data.cost
    assert cost.cached_tokens == 4
    assert cost.cache_read_tokens is None
    assert cost.cache_write_tokens is None
    assert cost.extra_cost is None
    assert cost.extra_breakdown is None
    assert cost.total == Decimal("0.003")
