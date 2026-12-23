"""Devices that take one stream at a time."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import ClassVar, Protocol
from weakref import WeakValueDictionary


class LineUser(Protocol):
    """Something that streams over a shared line."""

    def on_line_lost(self) -> None:
        """Stop streaming, because another user took the line."""


class SharedLine:
    """
    Lets the newest stream to a device win, and keeps the one before it from taking it back.

    That one gets its turn again once the line is free.
    """

    _lines: ClassVar[WeakValueDictionary[str, SharedLine]] = WeakValueDictionary()

    def __init__(self) -> None:
        """Initialize a free line; use `to` to share one."""
        self._holder: LineUser | None = None
        self._displaced: list[LineUser] = []
        # streams that ended and are still giving their lights back
        self._closing: set[asyncio.Task[None]] = set()

    @classmethod
    def to(cls, device: str) -> SharedLine:
        """
        Return the line to a device.

        :param device: Identifies the device.
        """
        line = cls._lines.get(device)
        if line is None:
            line = cls._lines[device] = cls()
        return line

    @property
    def is_free(self) -> bool:
        """Return whether nothing streams or waits for its turn."""
        return self._holder is None and not self._displaced

    async def take(self, user: LineUser) -> bool:
        """
        Take the line over, and wait until the streams before are really gone.

        :param user: Who wants to stream.
        :return: Whether the user has the line now.
        """
        if self._holder is not user:
            if self._holder is not None:
                if user in self._displaced:
                    return False
                self._displaced.append(self._holder)
                self._holder.on_line_lost()
            if user in self._displaced:
                self._displaced.remove(user)
            self._holder = user
        await self.settled()
        return self._holder is user

    def leave(self, user: LineUser) -> None:
        """
        Free the line, or give up waiting for it.

        :param user: Who no longer wants to stream.
        """
        if self._holder is user:
            self._holder = None
        if user in self._displaced:
            self._displaced.remove(user)

    def close(self, ending: Coroutine[None, None, None]) -> None:
        """
        Run the end of a stream, even when the caller is cancelled.

        :param ending: Gives the lights back; must not raise.
        """
        task = asyncio.create_task(ending)
        self._closing.add(task)
        task.add_done_callback(self._on_closed)

    async def settled(self) -> None:
        """Wait until every stream that ended gave its lights back."""
        if self._closing:
            await asyncio.wait(set(self._closing))

    def _on_closed(self, task: asyncio.Task[None]) -> None:
        """Forget a stream that ended; as a callback of its task this keeps the line until then."""
        self._closing.discard(task)
