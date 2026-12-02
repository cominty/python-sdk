from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import httpx
import respx

from cominty_sdk import AsyncCominty, Message, MessageCost, events

MakeMessage = Callable[..., dict[str, Any]]
MakeEvent = Callable[..., dict[str, Any]]
Jsonl = Callable[..., str]

_BREAKDOWN_ITEM = {
    "category": "media",
    "provider": "google",
    "resource": "image",
    "amount": "0.04",
    "quantity": "1",
    "unit": "generation",
    "model_or_tier": "gemini-nano-banana-2.1",
}
_MESSAGE_COST = {
    "input_tokens": 64110,
    "cache_read_tokens": 47069,
    "cache_write_tokens": 15979,
    "input_cost": "0.02491625",
    "output_tokens": 485,
    "output_cost": "0.0023034",
    "extra_cost": "0.04",
    "total": "0.06721965",
}


def _stream_path(message_id: str) -> str:
    return f"/chat/messages/{message_id}/stream"


async def _collect(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    ids: SimpleNamespace,
    *lines: dict[str, Any],
) -> list[events.AnyEvent]:
    mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(200, text=jsonl(*lines))
    )
    return [event async for event in client.chat.stream(UUID(ids.assistant_msg))]


async def test_llm_success_carries_cost_and_truncated(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event(
            "llm",
            correlation_id=1,
            status="running",
            data={"description": "Reasoning", "model": "Claude Haiku 4.5"},
        ),
        make_event(
            "llm",
            correlation_id=1,
            status="success",
            data={
                "description": "I will write the file first.",
                "model": "Claude Haiku 4.5",
                "truncated": True,
                "cost": {
                    "failed": False,
                    "input_tokens": 15455,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 15445,
                    "output_tokens": 282,
                    "input_cost": "0.01931625",
                    "output_cost": "0.00141",
                    "total": "0.02072625",
                },
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    running, success = collected
    assert isinstance(running, events.LlmStep)
    assert running.data.cost is None
    assert running.data.truncated is False
    assert isinstance(success, events.LlmStep)
    assert success.data.truncated is True
    assert isinstance(success.data.cost, events.LlmCallCost)
    assert success.data.cost.cache_write_tokens == 15445
    assert success.data.cost.total == Decimal("0.02072625")
    assert success.data.cost.failed is False


async def test_intermediary_update_carries_truncated(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event("intermediary_update", data={"message": "Working on it", "truncated": True}),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    update = collected[0]
    assert isinstance(update, events.IntermediaryUpdate)
    assert update.data.truncated is True


async def test_tool_call_running_carries_arguments_and_meta(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    meta = {
        "content": {
            "_cmt_meta": {
                "truncated": True,
                "reason": "max_string_len",
                "type": "string",
                "original_len": 443,
                "kept_len": 200,
            }
        }
    }
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event(
            "tool_call",
            correlation_id=2,
            status="running",
            data={
                "name": "write_file",
                "description": "Write hello text",
                "arguments": {"path": "/home/cominty/a.txt", "content": "hello..."},
                "truncated": True,
                "meta_arguments": meta,
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    call = collected[0]
    assert isinstance(call, events.ToolCall)
    assert call.data.arguments == {"path": "/home/cominty/a.txt", "content": "hello..."}
    assert call.data.truncated is True
    assert call.data.meta_arguments == meta
    assert call.data.cost is None
    assert call.data.message is None


async def test_tool_call_success_carries_output_and_paid_cost(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event(
            "tool_call",
            correlation_id=3,
            status="success",
            data={
                "name": "generate_image",
                "description": "Generate the cover image",
                "message": "Image generated and saved to /home/cominty/cover.png",
                "truncated": False,
                "cost": {"total": "0.04", "breakdown": [_BREAKDOWN_ITEM]},
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    call = collected[0]
    assert isinstance(call, events.ToolCall)
    assert call.data.arguments is None
    assert call.data.truncated is False
    assert isinstance(call.data.cost, events.ToolCallCost)
    assert call.data.cost.total == Decimal("0.04")
    item = call.data.cost.breakdown[0]
    assert isinstance(item, events.CostBreakdownItem)
    assert item.category == "media"
    assert item.amount == Decimal("0.04")
    assert item.quantity == Decimal("1")
    assert item.unit == "generation"
    assert item.model_or_tier == "gemini-nano-banana-2.1"


async def test_tool_call_error_carries_constant_text_and_cost(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event(
            "tool_call",
            correlation_id=4,
            status="error",
            data={
                "name": "generate_video",
                "description": "Generate the clip",
                "error": "Unexpected error while running the tool",
                "cost": {
                    "total": "0.5",
                    "breakdown": [
                        {
                            "category": "media",
                            "provider": "google",
                            "resource": "video",
                            "amount": "0.5",
                        }
                    ],
                },
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    call = collected[0]
    assert isinstance(call, events.ToolCall)
    assert call.data.error == "Unexpected error while running the tool"
    assert call.data.cost is not None
    assert call.data.cost.breakdown[0].quantity is None
    assert call.data.cost.breakdown[0].unit is None


async def test_result_carries_duration_and_full_cost(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_event: MakeEvent,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    collected = await _collect(
        client,
        mock_api,
        jsonl,
        ids,
        make_event(
            "result",
            data={
                "reply": "done",
                "duration_ms": 12729,
                "cost": {
                    "failed": False,
                    "input_tokens": 64110,
                    "cached_tokens": 47069,
                    "cache_read_tokens": 47069,
                    "cache_write_tokens": 15979,
                    "output_tokens": 485,
                    "input_cost": "0.02491625",
                    "output_cost": "0.0023034",
                    "extra_cost": "0.04",
                    "extra_breakdown": [_BREAKDOWN_ITEM],
                    "total": "0.06721965",
                },
            },
        ),
        make_message(id=ids.assistant_msg, role="assistant"),
    )

    result = collected[0]
    assert isinstance(result, events.Result)
    assert result.data.duration_ms == 12729
    cost = result.data.cost
    assert cost.cache_read_tokens == cost.cached_tokens == 47069
    assert cost.cache_write_tokens == 15979
    assert cost.extra_cost == Decimal("0.04")
    assert cost.extra_breakdown is not None
    assert cost.extra_breakdown[0].resource == "image"
    assert cost.total == Decimal("0.06721965")


async def test_terminal_message_of_stream_carries_duration_and_cost(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    jsonl: Jsonl,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    mock_api.get(_stream_path(ids.assistant_msg)).mock(
        return_value=httpx.Response(
            200,
            text=jsonl(
                make_message(
                    id=ids.assistant_msg,
                    role="assistant",
                    content="done",
                    duration_ms=12729,
                    cost=_MESSAGE_COST,
                )
            ),
        )
    )

    message = await client.chat.stream(UUID(ids.assistant_msg)).result()

    assert message.duration_ms == 12729
    assert isinstance(message.cost, MessageCost)
    assert message.cost.total == Decimal("0.06721965")
    assert message.cost.extra_cost == Decimal("0.04")
    assert message.cost.cache_write_tokens == 15979


async def test_thread_messages_expose_duration_and_cost(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    make_message: MakeMessage,
    make_thread: Callable[..., dict[str, Any]],
    ids: SimpleNamespace,
) -> None:
    thread = make_thread(
        messages=[
            make_message(id=ids.user_msg, role="user", content="hi"),
            make_message(
                id=ids.assistant_msg,
                role="assistant",
                content="done",
                duration_ms=12729,
                cost={**_MESSAGE_COST, "extra_cost": None},
            ),
        ]
    )
    mock_api.get(f"/chat/{ids.thread}").mock(return_value=httpx.Response(200, json=thread))

    loaded = await client.threads.get(ids.thread)

    user, assistant = loaded.messages
    assert user.duration_ms is None
    assert user.cost is None
    assert assistant.duration_ms == 12729
    assert assistant.cost is not None
    assert assistant.cost.extra_cost is None
    assert assistant.cost.total == Decimal("0.06721965")


async def test_cancelled_message_may_have_no_cost_yet(
    client: AsyncCominty,
    mock_api: respx.MockRouter,
    make_message: MakeMessage,
    ids: SimpleNamespace,
) -> None:
    mock_api.post(f"/chat/messages/{ids.assistant_msg}/cancel").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ids.assistant_msg, role="assistant", status="cancelled")
        )
    )

    cancelled = await client.chat.cancel(ids.assistant_msg)

    assert isinstance(cancelled, Message)
    assert cancelled.duration_ms is None
    assert cancelled.cost is None
