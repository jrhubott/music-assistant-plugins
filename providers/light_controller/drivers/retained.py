"""A topic that always holds the latest state, because the broker keeps it."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

LOGGER = logging.getLogger(__name__)

# Publishes a message that the broker keeps: the topic and the payload.
type Publish = Callable[[str, str], Awaitable[None]]


class RetainedTopic:
    """Publishes a state as JSON whenever it changed, skipping what it had no time for."""

    def __init__(self, topic: str, publish: Publish) -> None:
        """
        Initialize the topic.

        :param topic: Its name.
        :param publish: Publishes a message, raising when it does not get through.
        """
        self._topic = topic
        self._publish = publish
        self._state: Mapping[str, Any] | None = None
        self._changed = asyncio.Event()
        self._sender: asyncio.Task[None] | None = None

    @property
    def is_open(self) -> bool:
        """Return whether changes get through."""
        return self._sender is not None and not self._sender.done()

    def open(self, known: Mapping[str, Any] | None = None) -> None:
        """
        Start publishing.

        :param known: A state that need not be published until it changes.
        """
        self._state = known
        self._changed.clear()
        self._sender = asyncio.create_task(self._send_changes())

    def update(self, state: Mapping[str, Any]) -> None:
        """
        Set the state; never blocks.

        :param state: The new state, which can be stored as JSON.
        """
        if state != self._state:
            self._state = state
            self._changed.set()

    async def close(self, last: Mapping[str, Any]) -> None:
        """
        Stop publishing; safe to call repeatedly.

        :param last: The state to leave behind.
        """
        sender, self._sender = self._sender, None
        if sender is None:
            return
        was_open = not sender.done()
        sender.cancel()
        await asyncio.wait({sender})
        if was_open:
            try:
                await self._send(last)
            except Exception as err:  # noqa: BLE001 - Home Assistant may be gone already
                LOGGER.debug("The last state of '%s' was not published: %s", self._topic, err)

    async def _send_changes(self) -> None:
        """Publish the latest state after each change, until one does not get through."""
        while True:
            await self._changed.wait()
            self._changed.clear()
            try:
                await self._send(self._state or {})
            except Exception as err:  # noqa: BLE001 - the driver is started again
                LOGGER.warning("Could not publish to '%s': %s", self._topic, err)
                return

    async def _send(self, state: Mapping[str, Any]) -> None:
        """Publish a state."""
        await self._publish(self._topic, json.dumps(state, ensure_ascii=False))
