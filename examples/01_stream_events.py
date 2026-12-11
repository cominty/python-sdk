"""Stream an agent's progress events live, then print the final answer.

    python examples/01_stream_events.py

Start a thread, then iterate the run to watch the agent work (tool calls, LLM
steps, and the final result event) as they arrive. With ``text_deltas=True`` the
stream also carries the reply as it is written; ``LiveReply`` assembles it. The
finished reply is captured for you and returned by ``text()``.
"""

from __future__ import annotations

import asyncio

import _pretty as pretty
from _shared import AGENT_ID, make_client

from cominty_sdk import LiveReply, events


async def main() -> None:
    async with make_client() as client:
        run = await client.chat.start(
            agent_id=AGENT_ID,
            message="What can you help me with? Answer in one sentence.",
            text_deltas=True,
        )
        pretty.header(run.thread.id, run.message_id)

        # pretty.render() prints each event as one aligned, color-coded row
        # (color = status, icon = event type); text_delta chunks go through
        # LiveReply, which keeps only the text of the call being written.
        live = LiveReply()
        async for event in run:
            live.apply(event)
            if isinstance(event, events.TextDelta):
                pretty.live(live.text)
            else:
                pretty.render(event)

        pretty.answer(await run.text())


if __name__ == "__main__":
    asyncio.run(main())
