"""
Serves the page of the light positions, which `web/light_controller` in the repository builds.

The server runs the page in a sandbox without a login. Each request arrives as the user who opened
it. The page never gets the settings of an output, because those can hold keys.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from aiohttp import web
from music_assistant_models.auth import Scope

from music_assistant.controllers.webserver.helpers.auth_middleware import (
    get_current_user,
    has_scope,
)

from .engine.identify import IdentifyError, LightsBusyError
from .engine.preview import PREVIEWS, RATE_HZ, render_preview
from .positions import read_position

if TYPE_CHECKING:
    from .engine.zone import Zone
    from .provider import LightControllerProvider

type Command = Callable[[LightControllerProvider, dict[str, Any]], Awaitable[Any]]

FILES: Final[Path] = Path(__file__).parent / "web"
# What a user needs to open the page.
PAGE_SCOPE: Final[Scope] = Scope.CONFIG_PROVIDERS_WRITE
_KEEP_ALIVE_S: Final[float] = 25.0


class PageError(Exception):
    """A command that can not be done; the page has a text for the code."""

    def __init__(self, code: str, status: int = 400) -> None:
        """
        Initialize the error.

        :param code: What is wrong, for the page.
        :param status: The HTTP status.
        """
        super().__init__(code)
        self.code = code
        self.status = status


async def serve_page(
    provider: LightControllerProvider, request: web.Request, path: str
) -> web.StreamResponse:
    """
    Answer a request of the page.

    :param provider: The zone whose lights it shows.
    :param request: The request.
    :param path: The path below the address of the page.
    """
    # the server checks this too, but nothing here may depend on that alone
    user = get_current_user()
    if user is None or not has_scope(user, PAGE_SCOPE):
        return web.json_response({"code": "forbidden"}, status=403)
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
    provider: LightControllerProvider, request: web.Request, name: str
) -> web.Response:
    """Run a command and answer with its result, or with why it failed."""
    try:
        args = json.loads(await request.read() or b"{}")
        if not isinstance(args, dict) or name not in _COMMANDS:
            raise PageError("invalid")  # noqa: TRY301
        result = await _COMMANDS[name](provider, args)
    except PageError as err:
        return web.json_response({"code": err.code}, status=err.status)
    except KeyError, TypeError, ValueError:
        return web.json_response({"code": "invalid"}, status=400)
    response = web.json_response(result)
    response.enable_compression()
    return response


async def _get_layout(provider: LightControllerProvider, args: dict[str, Any]) -> dict[str, Any]:
    """Return the lights of the zone; `refresh` asks the outputs first."""
    if args.get("refresh"):
        await provider.refresh_outputs()
    zone = _zone_of(provider)
    moved = provider.positions
    return {
        "zone": provider.instance_name_postfix or provider.name,
        "previews": PREVIEWS,
        "has_other_lights": provider.has_other_lights,
        "outputs": [
            {
                "id": output.output_id,
                "kind": output.kind.name,
                "name": output.settings.title,
                "positions_from": output.kind.positions_from,
                "is_silent": output.output_id in provider.silent_outputs,
                "lights": [
                    {
                        # its place in the colors of a preview
                        "index": index,
                        "key": zone.lights[index].key,
                        "name": zone.lights[index].name,
                        "default": zone.default_lights[index].position,
                        "moved": moved.get(zone.lights[index].key),
                    }
                    for index in indexes
                ],
            }
            for output, indexes in provider.light_groups
        ],
    }


async def _move(provider: LightControllerProvider, args: dict[str, Any]) -> dict[str, Any]:
    """Store new places; None puts a light back on the last known place of its output."""
    known = {light.key for light in _zone_of(provider).lights if light.key}
    positions = dict(args["positions"])
    if not positions.keys() <= known:
        raise PageError("unknown_light")
    changes = {
        str(key): None if value is None else read_position(value)
        for key, value in positions.items()
    }
    provider.move_lights(changes, str(args.get("source") or ""))
    return {}


async def _reset(provider: LightControllerProvider, args: dict[str, Any]) -> dict[str, Any]:
    """Put lights back to the places of their outputs, as those are now."""
    keys = _keys_of(provider, args)
    zone = _zone_of(provider)
    groups = [
        output
        for output, indexes in provider.light_groups
        if output.kind.positions_from and any(zone.lights[i].key in keys for i in indexes)
    ]
    if groups:
        await provider.refresh_outputs()
        if any(output.output_id in provider.silent_outputs for output in groups):
            # nothing is reset, so that no places get lost for old ones
            raise PageError("silent", 503)
    provider.move_lights(dict.fromkeys(keys), str(args.get("source") or ""))
    return await _get_layout(provider, {})


async def _identify(provider: LightControllerProvider, args: dict[str, Any]) -> dict[str, Any]:
    """Make lights flash."""
    try:
        await _zone_of(provider).identify(_keys_of(provider, args))
    except IdentifyError as err:
        code = "busy" if isinstance(err, LightsBusyError) else "unreachable"
        raise PageError(code, 503) from err
    return {}


async def _preview(provider: LightControllerProvider, args: dict[str, Any]) -> dict[str, Any]:
    """Return the colors of a light show in the present layout."""
    lights = _zone_of(provider).lights
    if not lights:
        raise PageError("invalid")
    preview = await asyncio.to_thread(render_preview, str(args["effect"]), lights)
    return {
        "rate": RATE_HZ,
        "speed": preview.speed,
        "count": len(preview.frames),
        "frames": base64.b64encode(b"".join(preview.frames)).decode(),
    }


async def _reload(provider: LightControllerProvider, _args: dict[str, Any]) -> dict[str, Any]:
    """Start the zone again with the lights its outputs have now."""
    provider.reload()
    return {}


_COMMANDS: Final[dict[str, Command]] = {
    "layout": _get_layout,
    "move": _move,
    "reset": _reset,
    "identify": _identify,
    "preview": _preview,
    "reload": _reload,
}


def _zone_of(provider: LightControllerProvider) -> Zone:
    """Return the zone, which is gone while it starts again."""
    if provider.zone is None:
        raise PageError("not_running", 503)
    return provider.zone


def _keys_of(provider: LightControllerProvider, args: dict[str, Any]) -> set[str]:
    """Return the lights that a command is for."""
    keys = {str(key) for key in args["keys"]}
    if not keys or not keys <= {light.key for light in _zone_of(provider).lights if light.key}:
        raise PageError("unknown_light")
    return keys


async def _stream_events(
    provider: LightControllerProvider, request: web.Request
) -> web.StreamResponse:
    """Tell the page who changed the lights, until it closes."""
    changes: asyncio.Queue[str] = asyncio.Queue()
    response = web.StreamResponse(
        # a proxy such as nginx would otherwise hold the events back
        headers={"Content-Type": "text/event-stream", "X-Accel-Buffering": "no"}
    )
    unsubscribe = provider.subscribe(changes.put_nowait)
    try:
        await response.prepare(request)
        await response.write(b": connected\n\n")
        while True:
            try:
                async with asyncio.timeout(_KEEP_ALIVE_S):
                    message = f"data: {json.dumps(await changes.get())}\n\n"
            except TimeoutError:
                message = ": still here\n\n"
            await response.write(message.encode())
    except ConnectionError:
        return response
    finally:
        unsubscribe()


def _find_file(path: str) -> Path | None:
    """
    Return a file of the page, or None when there is none by that name.

    :param path: The path below the folder with the page.
    """
    root = FILES.resolve()
    file = (root / path).resolve()
    return file if file.is_relative_to(root) and file.is_file() else None
