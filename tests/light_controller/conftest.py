"""Simulated devices for the plugin in a real server."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
from hue_entertainment import HueEntertainmentAPI

from .fake_hue_bridge import FakeHueBridge, FakeStreamer
from .test_e131 import Receiver


@pytest.fixture
async def bridge(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeHueBridge]:
    fake = FakeHueBridge()
    await fake.start()
    monkeypatch.setattr(HueEntertainmentAPI, "base_url", fake.url)
    yield fake
    await fake.close()


@pytest.fixture
def streamers(monkeypatch: pytest.MonkeyPatch) -> list[FakeStreamer]:
    made: list[FakeStreamer] = []

    def make() -> FakeStreamer:
        made.append(FakeStreamer())
        return made[-1]

    monkeypatch.setattr("hue_entertainment.session.HueDtlsStreamer", make)
    return made


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    node = Receiver()
    yield node
    node.close()
