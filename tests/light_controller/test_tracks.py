"""Following which track plays and which one takes over."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest

from light_controller.adapters import tracks
from light_controller.adapters.tracks import TrackFollower
from light_controller.engine.audio import TrackEvent, TrackInfo, UpcomingTrack
from light_controller.engine.color import Color
from music_assistant.providers.sendspin.player import SendspinPlayer

RED = SimpleNamespace(
    background_dark=None,
    background_light=None,
    primary=(255, 0, 0),
    accent=None,
    on_dark=None,
    on_light=None,
)


class Playback:
    """A queue with a player, and what the follower reports about them."""

    def __init__(self) -> None:
        self.reported: list[TrackEvent] = []
        self.queue = SimpleNamespace(
            current_item=_item("a"), next_item=None, corrected_elapsed_time=0.0
        )
        self.items = {"b": _item("b", seek_position=6), "c": _item("c")}
        self.player = Mock(spec=SendspinPlayer)
        self.plan(None)
        self.mass = SimpleNamespace(
            players=SimpleNamespace(
                get_player_by_protocol=Mock(),
                get_active_queue=lambda _: self.queue,
                get_protocol=lambda client_id: self.player if client_id == "speaker" else None,
            ),
            player_queues=SimpleNamespace(get_item=lambda _, item_id: self.items.get(item_id)),
            metadata=SimpleNamespace(get_image_url=lambda image, **_: f"http://test/{image}"),
        )

    def plan(self, item_id: str | None, start_us: int = 0) -> None:
        """Let the player know what follows."""
        media = SimpleNamespace(source_id="queue", queue_item_id=item_id)
        upcoming = None if item_id is None else (None, media, start_us)
        self.player.playback_session = SimpleNamespace(upcoming_item=lambda: upcoming)

    async def wait_for(self, condition: Callable[[TrackEvent], bool]) -> TrackEvent:
        """Return the latest report once it fits."""
        async with asyncio.timeout(2):
            while not self.reported or not condition(self.reported[-1]):  # noqa: ASYNC110
                await asyncio.sleep(0.001)
        return self.reported[-1]


def _item(item_id: str, seek_position: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        queue_item_id=item_id,
        name=item_id.upper(),
        duration=None,
        image=item_id,
        media_item=None,
        streamdetails=SimpleNamespace(seek_position=seek_position, stream_metadata=None),
    )


@pytest.fixture
async def playback(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[Playback]:
    async def palette(_mass: object, url: str) -> object:
        if url.endswith("c"):
            raise RuntimeError("no such image")
        return RED

    monkeypatch.setattr(tracks, "get_palette_for_url", palette)
    monkeypatch.setattr(tracks, "_INTERVAL_S", 0.005)
    playback = Playback()
    members = [SimpleNamespace(client_id="lights"), SimpleNamespace(client_id="speaker")]
    client = SimpleNamespace(client_id="lights", group=SimpleNamespace(clients=members))
    follower = TrackFollower(cast("Any", playback.mass))
    task = asyncio.create_task(
        follower.run(cast("Any", client), lambda: 7, playback.reported.append)
    )
    yield playback
    task.cancel()


async def test_reports_each_change_once(playback: Playback) -> None:
    assert await playback.wait_for(lambda _: True) == TrackEvent(
        7, "a", info=TrackInfo("A"), start_us=7
    )
    await asyncio.sleep(0.05)
    assert len(playback.reported) == 1
    playback.queue.current_item = _item("b")
    assert await playback.wait_for(lambda event: event.track_id == "b") == TrackEvent(
        7, "b", info=TrackInfo("B"), start_us=7
    )


async def test_the_next_track_comes_with_its_overlap_and_colors(playback: Playback) -> None:
    playback.plan("b", 90)
    event = await playback.wait_for(lambda event: event.upcoming is not None)
    assert event.upcoming == UpcomingTrack("b", 90, 6_000_000, None)
    event = await playback.wait_for(
        lambda event: event.upcoming is not None and event.upcoming.colors is not None
    )
    assert event.upcoming == UpcomingTrack("b", 90, 6_000_000, {"primary": Color(1.0)})
    playback.plan(None)
    await playback.wait_for(lambda event: event.upcoming is None)


async def test_colors_never_carry_over_to_another_track(playback: Playback) -> None:
    playback.plan("b", 90)
    await playback.wait_for(
        lambda event: event.upcoming is not None and event.upcoming.colors is not None
    )
    # its colors cannot be looked up
    playback.plan("c", 120)
    event = await playback.wait_for(
        lambda event: event.upcoming is not None and event.upcoming.track_id == "c"
    )
    await asyncio.sleep(0.03)
    assert event is playback.reported[-1]
    assert event.upcoming == UpcomingTrack("c", 120, 0, None)


async def test_a_failure_does_not_stop_it(playback: Playback) -> None:
    await playback.wait_for(lambda _: True)
    queue, playback.queue = playback.queue, cast("Any", 5)
    await asyncio.sleep(0.03)
    playback.queue = queue
    queue.current_item = _item("b")
    await playback.wait_for(lambda event: event.track_id == "b")


async def test_tells_what_is_next_and_when_the_track_started(playback: Playback) -> None:
    event = await playback.wait_for(lambda _: True)
    playback.queue.next_item = _item("b")
    event = await playback.wait_for(lambda event: event.next_info is not None)
    assert event.next_info == TrackInfo("B")
    assert event.start_us == 7
    # the queue only knows about where it is
    playback.queue.corrected_elapsed_time = 1.0
    await asyncio.sleep(0.03)
    assert playback.reported[-1] is event
    playback.queue.corrected_elapsed_time = 30.0
    await playback.wait_for(lambda event: event.start_us == 7 - 30_000_000)
