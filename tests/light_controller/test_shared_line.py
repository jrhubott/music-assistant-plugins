"""Devices that take one stream at a time."""

from __future__ import annotations

import asyncio

from light_controller.drivers.shared_line import SharedLine


class User:
    """Streams over a line and takes a moment to stop."""

    def __init__(self, line: SharedLine) -> None:
        self.line = line
        self.is_streaming = False
        self.release = asyncio.Event()

    async def start(self) -> None:
        self.is_streaming = await self.line.take(self)

    def on_line_lost(self) -> None:
        self.line.close(self._end())

    async def _end(self) -> None:
        await self.release.wait()
        self.is_streaming = False


async def test_newest_wins_and_waits_for_the_one_before() -> None:
    line = SharedLine()
    old, new = User(line), User(line)
    await old.start()
    starting = asyncio.create_task(new.start())
    await asyncio.sleep(0.01)
    assert old.is_streaming
    assert not starting.done()
    old.release.set()
    await starting
    assert (old.is_streaming, new.is_streaming) == (False, True)


async def test_the_one_before_waits_until_the_line_is_free() -> None:
    line = SharedLine()
    old, new = User(line), User(line)
    old.release.set()
    await old.start()
    await new.start()
    await old.start()
    assert not old.is_streaming
    line.leave(new)
    await old.start()
    assert old.is_streaming


async def test_a_line_is_shared_while_a_stream_still_ends() -> None:
    line = SharedLine.to("bridge")
    assert SharedLine.to("bridge") is line
    assert SharedLine.to("other") is not line
    release = asyncio.Event()
    ended = []

    async def end() -> None:
        await release.wait()
        ended.append(True)

    line.close(end())
    del line
    settling = asyncio.create_task(SharedLine.to("bridge").settled())
    await asyncio.sleep(0.01)
    assert not settling.done()
    release.set()
    await settling
    assert ended
