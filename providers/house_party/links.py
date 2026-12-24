"""
Links that open the screens of the plugin without a password.

The links hold a join code of the server, which the screen exchanges for a token of an account
that can only look, and switch Just Us Mode. There are three:

- The guest link, in the QR code, signs a phone in as a guest until the party ends.
- The TV link signs a screen in for good: its code does not run out for ten years. The token it is
  exchanged for lasts a day, so the screen keeps the code and exchanges it again.
- The menu entry in the app opens the screen with a code that works once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant.helpers.datetime import utc
from music_assistant.helpers.guest_access import get_or_create_guest_user

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant

ROUTE = "/house_party"
# Not the account of the dashboards that Music Assistant casts: revoking the TV link must not end
# those, nor must switching off the built-in Party plugin end this one.
SCREEN_USERNAME = "house_party_screen"
SCREEN_DISPLAY_NAME = "House Party Screen"
TV_DEVICE_NAME = "House Party TV Link"
TV_CODE_EXPIRY_HOURS = 24 * 365 * 10


async def get_tv_code(mass: MusicAssistant) -> str | None:
    """
    Return the code of the active TV link, if there is one.

    :param mass: The MusicAssistant instance.
    """
    auth = mass.webserver.auth
    if not (user := await auth.get_user_by_username(SCREEN_USERNAME)):
        return None
    cursor = await auth.database.execute(
        """
        SELECT code FROM join_codes
        WHERE user_id = :user_id
        AND device_name = :device_name
        AND expires_at > :now
        ORDER BY created_at DESC
        LIMIT 1
        """,
        {"user_id": user.user_id, "device_name": TV_DEVICE_NAME, "now": utc().isoformat()},
    )
    row = await cursor.fetchone()
    return str(row["code"]) if row else None


async def create_tv_code(mass: MusicAssistant) -> str:
    """
    Replace any TV link with a new one and return its code.

    :param mass: The MusicAssistant instance.
    """
    if await get_tv_code(mass):
        await revoke_tv_access(mass)
    user = await get_or_create_guest_user(mass, SCREEN_USERNAME, SCREEN_DISPLAY_NAME)
    code, _expires_at = await mass.webserver.auth.generate_join_code(
        user, expires_in_hours=TV_CODE_EXPIRY_HOURS, max_uses=0, device_name=TV_DEVICE_NAME
    )
    return code


async def create_screen_code(mass: MusicAssistant) -> str:
    """
    Return a code that opens the party screen once.

    :param mass: The MusicAssistant instance.
    """
    user = await get_or_create_guest_user(mass, SCREEN_USERNAME, SCREEN_DISPLAY_NAME)
    code, _expires_at = await mass.webserver.auth.generate_join_code(
        user, expires_in_hours=1, max_uses=1, device_name=SCREEN_DISPLAY_NAME
    )
    return code


async def revoke_tv_access(mass: MusicAssistant) -> bool:
    """
    Revoke the TV link and sign out every party screen.

    :param mass: The MusicAssistant instance.
    :return: True when there was a TV link.
    """
    auth = mass.webserver.auth
    user = await auth.get_user_by_username(SCREEN_USERNAME, include_disabled=True)
    if not user:
        return False
    had_link = await get_tv_code(mass) is not None
    await auth.revoke_join_codes(user)
    await auth.revoke_tokens_for_user(user)
    return had_link


def build_guest_url(mass: MusicAssistant, code: str) -> str:
    """
    Build the address guests open to join.

    Uses the external address when there is one, which also works away from home.

    :param mass: The MusicAssistant instance.
    :param code: The join code of the guests.
    """
    base_url = mass.webserver.external_url or mass.webserver.base_url
    return f"{base_url}{ROUTE}/guest?join={code}"


def build_tv_url(mass: MusicAssistant, code: str) -> str:
    """
    Build the address a TV on the home network opens to show the party.

    :param mass: The MusicAssistant instance.
    :param code: The code of the TV link.
    """
    return f"{mass.webserver.base_url}{ROUTE}/screen?tv={code}"
