"""Serves the guest page and the party screen, which `web/house_party` in the repository builds."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from aiohttp import web

from .links import ROUTE, create_screen_code

if TYPE_CHECKING:
    from collections.abc import Callable

    from music_assistant.mass import MusicAssistant

FILES = Path(__file__).parent / "web"
PAGES = frozenset({"guest", "screen"})
HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
}
# The names of the built assets change with their content.
ASSET_CACHE = "public, max-age=31536000, immutable"


def register_screens(mass: MusicAssistant) -> list[Callable[[], None]]:
    """
    Serve the screens on the web server of Music Assistant.

    :param mass: The MusicAssistant instance.
    :return: Callbacks that stop serving them.
    """
    return [
        mass.webserver.register_dynamic_route(path, _serve, "GET") for path in (ROUTE, f"{ROUTE}/*")
    ]


async def screen_response(mass: MusicAssistant) -> web.Response:
    """
    Send a browser to the party screen, signed in to look at it.

    :param mass: The MusicAssistant instance.
    """
    code = await create_screen_code(mass)
    # Relative to /provider_page/<session>/, because Home Assistant opens the server below a path
    # that only the browser knows.
    return web.Response(status=302, headers={"Location": f"../..{ROUTE}/screen?code={code}"})


async def _serve(request: web.Request) -> web.StreamResponse:
    """Serve a page or one of its files."""
    # the server matches a route by how it starts, so /house_partyx arrives here as well
    if request.path != ROUTE and not request.path.startswith(f"{ROUTE}/"):
        return web.Response(status=404)
    path = request.path.removeprefix(ROUTE).strip("/")
    if not path:
        below = "" if request.path.endswith("/") else ROUTE.removeprefix("/") + "/"
        return web.Response(status=302, headers={"Location": f"{below}screen"})
    is_page = path in PAGES
    file = await asyncio.to_thread(_find_file, "index.html" if is_page else path)
    if file is None:
        return web.Response(status=404)
    cache = "no-cache" if is_page else ASSET_CACHE
    return web.FileResponse(file, headers={**HEADERS, "Cache-Control": cache})


def _find_file(path: str) -> Path | None:
    """
    Return a file of the screens, or None when there is none by that name.

    :param path: The path below the folder with the screens.
    """
    root = FILES.resolve()
    file = (root / path).resolve()
    return file if file.is_relative_to(root) and file.is_file() else None
