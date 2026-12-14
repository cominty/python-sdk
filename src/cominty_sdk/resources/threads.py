from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from cominty_sdk.models.chat import Thread, ThreadSummary, UpdateThreadParams

if TYPE_CHECKING:
    from cominty_sdk._transport import AsyncTransport

__all__ = ["ThreadsResource"]


class ThreadsResource:
    def __init__(self, transport: AsyncTransport, *, user_id: str) -> None:
        self._transport = transport
        self._user_id = user_id

    async def list(
        self,
        *,
        limit: int = 50,
        page: int = 0,
        terms: list[str] | None = None,
        all_users: bool = False,
    ) -> list[ThreadSummary]:
        """
        List threads, newest first.

        Sends ``GET /chat``, by default only the threads tagged with the client's
        ``user_id``. Summaries do not include messages. Call :meth:`get` to load a
        thread's contents.

        Args:
            limit (int): Page size. Default is 50.
            page (int): Zero-based page index. Default is 0.
            terms (list[str] | None): Free-text search terms. Omit to list everything.
            all_users (bool): List every thread of the organization instead of only the
                ones tagged with the client's ``user_id``. Default is ``False``.

        Returns:
            list[ThreadSummary]: Matching thread summaries.
        """
        params: dict[str, object] = {"limit": limit, "page": page}
        if not all_users:
            params["user_id"] = self._user_id
        if terms is not None:
            params["terms"] = terms
        raw = await self._transport.request("GET", "/chat", params=params)
        return [ThreadSummary.model_validate(item) for item in raw]

    async def get(self, thread_id: str | UUID) -> Thread:
        """
        Fetch one thread, including its messages.

        Sends ``GET /chat/{thread_id}``.

        Args:
            thread_id (str | UUID): Thread to load.

        Returns:
            Thread: The thread and its message history.
        """
        raw = await self._transport.request("GET", f"/chat/{thread_id}")
        return Thread.model_validate(raw)

    async def update(
        self,
        thread_id: str | UUID,
        *,
        name: str | None = None,
        starred: bool | None = None,
    ) -> ThreadSummary:
        """
        Rename and/or star a thread.

        Sends ``PUT /chat/{thread_id}``. Only the fields you pass are sent.
        The response is a summary, without messages.

        Args:
            thread_id (str | UUID): Thread to update.
            name (str | None): New title. Omit it to leave the title unchanged.
            starred (bool | None): Starred flag. Omit it to leave the flag unchanged.

        Returns:
            ThreadSummary: The updated thread, without messages.
        """
        body = UpdateThreadParams(name=name, starred=starred).model_dump(
            mode="json", exclude_none=True
        )
        raw = await self._transport.request("PUT", f"/chat/{thread_id}", json_body=body)
        return ThreadSummary.model_validate(raw)

    async def archive(self, thread_id: str | UUID) -> None:
        """
        Archive a thread. This is a soft delete.

        Sends ``DELETE /chat/{thread_id}``.

        Args:
            thread_id (str | UUID): Thread to archive.

        Returns:
            None: The thread is archived.
        """
        await self._transport.request("DELETE", f"/chat/{thread_id}")
