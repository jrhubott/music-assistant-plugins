"""
Serves the page of House DJ, which `web/house_dj` in the repository builds.

The server runs the page in a sandbox without a login. Each request arrives as the user who opened
it, but only checked for the scope of the page: the commands check their own.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web
from music_assistant_models.auth import Scope
from music_assistant_models.enums import EventType, PlaybackState
from music_assistant_models.errors import (
    InsufficientPermissions,
    InvalidDataError,
    MusicAssistantError,
)

from music_assistant.controllers.webserver.helpers.auth_middleware import (
    get_current_user,
    has_scope,
)
from music_assistant.helpers.api import parse_arguments
from music_assistant.helpers.json import json_dumps

from .compat import queue_id_for

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from music_assistant_models.event import MassEvent

    from .provider import HouseDJProvider

    PageCommand = Callable[[HouseDJProvider, dict[str, Any]], Awaitable[Any]]

FILES = Path(__file__).parent / "web"
PLAYLIST_PAGE = 250
KEEP_ALIVE_SECONDS = 25


async def serve_page(
    provider: HouseDJProvider, request: web.Request, path: str
) -> web.StreamResponse:
    """
    Answer a request of the page.

    :param provider: House DJ.
    :param request: The request.
    :param path: The path below the address of the page.
    """
    if path.startswith("api/"):
        if request.method != "POST":
            return web.Response(status=405)
        return await _run_command(provider, request, path.removeprefix("api/"))
    if request.method != "GET":
        return web.Response(status=405)
    if path == "events":
        return await _stream_events(provider, request)
    file = await asyncio.to_thread(_find_file, path or "index.html")
    return web.Response(status=404) if file is None else web.FileResponse(file)


async def _run_command(
    provider: HouseDJProvider, request: web.Request, command: str
) -> web.Response:
    """Run a command for the page and answer with its result, or with why it failed."""
    try:
        args = json.loads(await request.read() or b"{}")
        if not isinstance(args, dict):
            raise InvalidDataError("The arguments must be an object")
        if (page_command := PAGE_COMMANDS.get(command)) is not None:
            scope, run = page_command
            _check_scope(scope)
            result = await run(provider, args)
        else:
            result = await _run_own_command(provider, command, args)
    except InsufficientPermissions as err:
        return _failure(403, err)
    except (MusicAssistantError, KeyError, TypeError, ValueError) as err:
        return _failure(400, err)
    return web.Response(text=json_dumps(result), content_type="application/json")


async def _run_own_command(provider: HouseDJProvider, command: str, args: dict[str, Any]) -> Any:
    """Run one of the `house_dj/...` commands, as the API of the server would."""
    if (entry := provider.commands.get(f"house_dj/{command}")) is None:
        raise InvalidDataError(f"Unknown command: {command}")
    _check_scope(entry[1])
    handler = provider.mass.command_handlers[f"house_dj/{command}"]
    parsed = parse_arguments(handler.signature, handler.type_hints, args)
    if isinstance(player_id := parsed.get("queue_id"), str):
        # the page knows a queue by its player
        parsed["queue_id"] = queue_id_for(provider.mass, player_id)
    result: Any = handler.target(**parsed)
    return await result


async def _get_context(provider: HouseDJProvider, _args: dict[str, Any]) -> dict[str, Any]:
    """Return what the user may do, and the players they may use."""
    players = provider.mass.players.all_player_states(return_unavailable=False)
    return {
        "can_edit": _may(Scope.CONFIG_PROVIDERS_WRITE),
        # picking a host takes the list of hosts
        "can_pick_dj": _may(Scope.CONFIG_PROVIDERS_READ) and _may(Scope.QUEUES_CONTROL),
        "players": sorted(
            (
                {
                    "player_id": player.player_id,
                    "name": player.name,
                    "playing": player.playback_state == PlaybackState.PLAYING,
                }
                for player in players
                if player.enabled and not player.synced_to
            ),
            key=lambda player: str(player["name"]).lower(),
        ),
    }


async def _get_playlists(provider: HouseDJProvider, _args: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the playlists in the library that the user may see."""
    playlists: list[dict[str, Any]] = []
    while True:
        batch = await provider.mass.music.playlists.library_items(
            limit=PLAYLIST_PAGE, offset=len(playlists), order_by="sort_name"
        )
        for item in batch:
            image = None
            if item.image is not None:
                image_id = provider.mass.metadata.compute_image_id(
                    item.image.provider, item.image.path
                )
                # relative to the page, because a proxy can serve the server below a path
                image = f"../../imageproxy/{image_id}?size=256"
            playlists.append(
                {
                    "item_id": item.item_id,
                    "provider": item.provider,
                    "name": item.name,
                    "image": image,
                }
            )
        if len(batch) < PLAYLIST_PAGE:
            return playlists


async def _play_show(provider: HouseDJProvider, args: dict[str, Any]) -> None:
    """Play a show on a player."""
    await provider.play_show(str(args["station_id"]), str(args["player_id"]))


async def _stop_show(provider: HouseDJProvider, args: dict[str, Any]) -> None:
    """Stop a show on every player the user may use."""
    await provider.stop_show(str(args["station_id"]))


PAGE_COMMANDS: dict[str, tuple[Scope, PageCommand]] = {
    "context": (Scope.PLAYERS_READ, _get_context),
    "playlists": (Scope.LIBRARY_READ, _get_playlists),
    "show/play": (Scope.QUEUES_CONTROL, _play_show),
    "show/stop": (Scope.QUEUES_CONTROL, _stop_show),
}


async def _stream_events(provider: HouseDJProvider, request: web.Request) -> web.StreamResponse:
    """Tell the page what to load again, until it closes."""
    changes: asyncio.Queue[str] = asyncio.Queue()

    def on_event(event: MassEvent) -> None:
        if event.event == EventType.PROVIDER_EVENT:
            if isinstance(event.data, dict):
                changes.put_nowait(str(event.data.get("event")))
        else:
            changes.put_nowait("players_updated")

    response = web.StreamResponse(
        # a proxy such as nginx would otherwise hold the events back
        headers={"Content-Type": "text/event-stream", "X-Accel-Buffering": "no"}
    )
    unsubscribe = [
        provider.mass.subscribe(on_event, EventType.PROVIDER_EVENT, provider.instance_id),
        provider.mass.subscribe(on_event, (EventType.PLAYER_ADDED, EventType.PLAYER_REMOVED)),
    ]
    try:
        await response.prepare(request)
        await response.write(b": connected\n\n")
        while True:
            try:
                async with asyncio.timeout(KEEP_ALIVE_SECONDS):
                    message = f"data: {await changes.get()}\n\n"
            except TimeoutError:
                message = ": still here\n\n"
            await response.write(message.encode())
    except ConnectionError:
        return response
    finally:
        for stop in unsubscribe:
            stop()


def _may(scope: Scope) -> bool:
    user = get_current_user()
    return user is not None and has_scope(user, scope)


def _check_scope(scope: Scope) -> None:
    if not _may(scope):
        raise InsufficientPermissions(f"This needs the permission {scope.value}")


def _failure(status: int, err: Exception) -> web.Response:
    # str() of a KeyError is quoted
    message = str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err)
    return web.json_response({"message": message or type(err).__name__}, status=status)


def _find_file(path: str) -> Path | None:
    """
    Return a file of the page, or None when there is none by that name.

    :param path: The path below the folder with the page.
    """
    root = FILES.resolve()
    file = (root / path).resolve()
    return file if file.is_relative_to(root) and file.is_file() else None
