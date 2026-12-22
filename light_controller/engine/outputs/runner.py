"""Keeps one driver running and sends it each frame at the right moment."""

from __future__ import annotations

import asyncio
import logging
from collections import deque

from ..frames.frame import Frame
from .driver import OutputDriver

LOGGER = logging.getLogger(__name__)

_CHECK_INTERVAL_S = 0.5
_FIRST_RETRY_S = 1.0
_LONGEST_RETRY_S = 30.0


class OutputRunner:
    """
    Runs one driver on its own, so that its trouble never reaches the other outputs.

    Starts the driver, starts it again when it fails, and holds frames back until the lights
    need them.
    """

    def __init__(self, driver: OutputDriver, *, first_retry_s: float = _FIRST_RETRY_S) -> None:
        """
        Initialize the runner.

        :param driver: The driver to run.
        :param first_retry_s: Wait after a first failure; doubles with each one that follows.
        """
        self.driver = driver
        self._first_retry_s = first_retry_s
        self._frames: deque[Frame] = deque()
        self._next_send_us: int | None = None
        self._failed = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        # the last start problem, so that a lasting one is logged only once
        self._problem: str | None = None

    def start(self) -> None:
        """Start the driver in the background."""
        if self._task is None:
            self._task = asyncio.create_task(self._supervise())

    async def stop(self) -> None:
        """Stop the driver and give the lights back; never raises."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.wait({task})
        self.clear()
        await self._close()

    def offer(self, frame: Frame) -> None:
        """
        Queue a frame.

        :param frame: The frame with only the colors of this driver's lights, later than the
            previous one.
        """
        if self.driver.is_ready:
            self._frames.append(frame)

    def clear(self) -> None:
        """Drop the queued frames."""
        self._frames.clear()
        self._next_send_us = None

    def tick(self, now_us: int) -> None:
        """
        Send the newest frame that is due, unless the driver had one too recently.

        :param now_us: The current moment, on the clock of the frames.
        """
        if not self.driver.is_ready:
            self.clear()
            return
        capabilities = self.driver.capabilities
        due_us = now_us + capabilities.latency_us
        while len(self._frames) > 1 and self._frames[1].timestamp_us <= due_us:
            self._frames.popleft()
        if not self._frames or self._frames[0].timestamp_us > due_us:
            return
        if self._next_send_us is not None and now_us < self._next_send_us:
            return
        # Counting from the planned moment keeps the average rate when ticks do not line up.
        planned_us = now_us if self._next_send_us is None else self._next_send_us
        interval_us = round(1_000_000 / capabilities.max_rate_hz)
        self._next_send_us = max(planned_us + interval_us, now_us)
        try:
            self.driver.send(self._frames.popleft().colors)
        except Exception:
            LOGGER.exception("Output '%s' failed to send; restarting it", self.driver.name)
            self._failed.set()

    async def _supervise(self) -> None:
        """Keep the driver ready until cancelled."""
        retry_s = self._first_retry_s
        while True:
            if not self.driver.is_ready and not self._failed.is_set():
                await self._start_driver()
            if self.driver.is_ready:
                self._problem = None
            if self.driver.is_ready and not await self._fails_within(_CHECK_INTERVAL_S):
                retry_s = self._first_retry_s
                continue
            if not self._failed.is_set():
                # the driver waits for something, which is no failure
                await asyncio.sleep(self._first_retry_s)
                continue
            await self._close()
            self._failed.clear()
            await asyncio.sleep(retry_s)
            retry_s = min(retry_s * 2, _LONGEST_RETRY_S)

    async def _start_driver(self) -> None:
        """Start the driver, noting when that fails."""
        try:
            await self.driver.start()
        except Exception as err:  # noqa: BLE001 - a driver may fail in any way
            problem = f"{type(err).__name__}: {err}"
            if problem != self._problem:
                LOGGER.warning("Output '%s' did not start: %s", self.driver.name, problem)
            self._problem = problem
            self._failed.set()

    async def _fails_within(self, timeout_s: float) -> bool:
        """Return whether a send fails within a while, as soon as it does."""
        try:
            async with asyncio.timeout(timeout_s):
                return await self._failed.wait()
        except TimeoutError:
            return False

    async def _close(self) -> None:
        """Close the driver, logging any trouble."""
        try:
            await self.driver.close()
        except Exception:
            LOGGER.exception("Output '%s' did not close cleanly", self.driver.name)
