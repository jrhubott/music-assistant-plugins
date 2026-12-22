"""The interface of a transport."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Transport[PayloadT](ABC):
    """Carries payloads to a device or network."""

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """Return whether payloads get through."""

    @abstractmethod
    async def open(self) -> None:
        """
        Open the connection; does nothing when it is open.

        :raises Exception: When it can not be opened.
        """

    @abstractmethod
    def send(self, payload: PayloadT) -> None:
        """
        Send a payload without blocking.

        :param payload: What to send.
        """

    @abstractmethod
    async def close(self) -> None:
        """Close the connection; safe to call repeatedly."""
