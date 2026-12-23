from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
import pytest
import respx

from cominty_sdk import (
    SERVER_DEFAULT,
    AssistantRun,
    AsyncCominty,
    IndexedDocumentsScope,
    InvalidParams,
    McpScope,
    MessageScope,
)

# Mirror the canonical ids in conftest (tests/ is not an importable package).
THREAD_ID = "11111111-1111-1111-1111-111111111111"
ASSISTANT_MSG_ID = "33333333-3333-3333-3333-333333333333"
USER_ID = "user_31HPTBuBvX20xlQNAbvxjOxPbKB"

MakeMessage = Callable[..., dict[str, Any]]


async def test_posts_to_thread_with_body(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(THREAD_ID, message="and again", agent_id="agt_1")

    request = route.calls.last.request
    assert request.method == "POST"
    assert request.url.path == f"/chat/{THREAD_ID}"
    # user_id comes from the client; "name" is start-only so never sent here.
    assert json.loads(request.content) == {
        "message": {"content": "and again"},
        "options": {"agent_id": "agt_1", "user_id": USER_ID},
    }


@pytest.mark.parametrize("explicit", [False, True])
async def test_omits_agent_id_to_keep_the_agent_of_the_thread(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage, explicit: bool
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    if explicit:
        await client.chat.send(THREAD_ID, message="and again", agent_id=None)
    else:
        await client.chat.send(THREAD_ID, message="and again")

    assert json.loads(route.calls.last.request.content) == {
        "message": {"content": "and again"},
        "options": {"user_id": USER_ID},
    }


async def test_omits_agent_id_with_every_other_option(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(
        THREAD_ID,
        message="and again",
        file_ids=["file_1"],
        message_scope=MessageScope(mcp=McpScope(enabled=False)),
        max_steps=10,
    )

    assert json.loads(route.calls.last.request.content) == {
        "message": {
            "content": "and again",
            "file_ids": ["file_1"],
            "scope": {"mcp": {"enabled": False}},
        },
        "options": {"user_id": USER_ID, "max_steps": 10},
    }


async def test_agent_id_of_another_type_raises_invalid_params(
    client: AsyncCominty, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}")

    with pytest.raises(InvalidParams) as exc:
        await client.chat.send(
            THREAD_ID,
            message="hi",
            agent_id=42,  # type: ignore[arg-type]
        )

    assert exc.value.errors[0]["param"] == "agent_id"
    assert not route.called


async def test_sends_an_empty_agent_id_as_given(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    # Never read as "left out": the API refuses it.
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(THREAD_ID, message="hi", agent_id="")

    assert json.loads(route.calls.last.request.content)["options"]["agent_id"] == ""


async def test_returns_run_for_new_reply(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    # POST /chat/{id} returns the new assistant Message directly (not a Thread).
    mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    run = await client.chat.send(THREAD_ID, message="hi", agent_id="agt_1")

    assert isinstance(run, AssistantRun)
    assert str(run.message_id) == ASSISTANT_MSG_ID  # the new assistant reply to stream


async def test_accepts_uuid_thread_id(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(UUID(THREAD_ID), message="hi", agent_id="agt_1")

    assert route.called


async def test_sends_max_steps_in_options_when_provided(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(THREAD_ID, message="yes, continue", agent_id="agt_1", max_steps=10)

    assert json.loads(route.calls.last.request.content)["options"]["max_steps"] == 10


@pytest.mark.parametrize("explicit", [False, True])
async def test_omits_max_steps_for_the_server_default(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage, explicit: bool
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    if explicit:
        await client.chat.send(THREAD_ID, message="hi", agent_id="agt_1", max_steps=SERVER_DEFAULT)
    else:
        await client.chat.send(THREAD_ID, message="hi", agent_id="agt_1")

    assert "max_steps" not in json.loads(route.calls.last.request.content)["options"]


@pytest.mark.parametrize("bad", [None, 0, -1, 2.5, True, "5"])
async def test_invalid_max_steps_raises_invalid_params(
    client: AsyncCominty, mock_api: respx.MockRouter, bad: object
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}")

    with pytest.raises(InvalidParams) as exc:
        await client.chat.send(
            THREAD_ID,
            message="hi",
            agent_id="agt_1",
            max_steps=bad,  # type: ignore[arg-type]
        )

    assert exc.value.errors[0]["param"] == "max_steps"
    assert not route.called


async def test_validation_fires_before_request(
    client: AsyncCominty, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}")

    with pytest.raises(InvalidParams) as exc:
        await client.chat.send(THREAD_ID, message="x" * 30_001, agent_id="a")

    assert not route.called
    assert str(exc.value).startswith("Invalid parameters for chat.send:")


async def test_sends_message_scope(
    client: AsyncCominty, mock_api: respx.MockRouter, make_message: MakeMessage
) -> None:
    route = mock_api.post(f"/chat/{THREAD_ID}").mock(
        return_value=httpx.Response(
            200, json=make_message(id=ASSISTANT_MSG_ID, role="assistant", live=True)
        )
    )

    await client.chat.send(
        THREAD_ID,
        message="only 2024",
        agent_id="agt_1",
        message_scope=MessageScope(
            indexed_documents=IndexedDocumentsScope(enabled=True, source_ids=[101]),
            mcp=McpScope(enabled=False),
        ),
    )

    body = json.loads(route.calls.last.request.content)
    assert body["message"]["scope"] == {
        "indexed_documents": {"enabled": True, "source_ids": [101], "document_ids": "*"},
        "mcp": {"enabled": False},
    }
    assert body["options"] == {"agent_id": "agt_1", "user_id": USER_ID}
