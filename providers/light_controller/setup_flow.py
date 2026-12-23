"""The setup screens of a zone: its name, and a menu to add, change and remove outputs."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Final, cast
from uuid import uuid4

from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from music_assistant.constants import CONF_PROVIDERS
from music_assistant.controllers.webserver.helpers.auth_middleware import has_scope
from music_assistant.models.setup_flow import SetupFlowError

from .outputs import (
    OUTPUT_KINDS,
    DriverContext,
    Output,
    OutputError,
    clean_up,
    dump_outputs,
    load_outputs,
)
from .provider import CONF_OUTPUTS, CONF_ZONE_NAME
from .web import PAGE_SCOPE

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession

    from .provider import LightControllerProvider

_ACTION: Final[str] = "action"
_SAVE: Final[str] = "save"
_PLACE: Final[str] = "place"
_CHANGE: Final[str] = "change"
_REMOVE: Final[str] = "remove"
_ADD: Final[str] = "add_"


async def run_setup(session: SetupSession) -> None:
    """
    Let the user put a zone together, new or existing.

    :param session: The setup session.
    """
    stored = session.context.setup_data
    name = str(stored.get(CONF_ZONE_NAME) or "")
    before = outputs = load_outputs(str(stored.get(CONF_OUTPUTS) or ""))
    errors: dict[str, str | SetupFlowError] = {}
    while True:
        name, action = await _ask_menu(session, name, outputs, errors)
        errors = {}
        try:
            if action == _SAVE and outputs:
                await session.finish({CONF_ZONE_NAME: name, CONF_OUTPUTS: dump_outputs(outputs)})
                if session.context.instance_id is not None:
                    await clean_up(
                        _left_behind(before, outputs),
                        DriverContext.of(session.mass, session.context.instance_id, name),
                    )
                return
            if action == _PLACE:
                await _place_lights(session)
                continue
            outputs = await _edit(session, name, action, outputs)
        except SetupFlowError as err:
            errors = {"base": err}
        except OutputError as err:
            errors = {"base": str(err)}


async def _ask_menu(
    session: SetupSession,
    name: str,
    outputs: Sequence[Output[Any]],
    errors: dict[str, str | SetupFlowError],
) -> tuple[str, str]:
    """Return the name of the zone and what to do next."""
    actions = [
        ConfigValueOption(f"{_ADD}{kind.name}", disabled=not await kind.is_available(session.mass))
        for kind in OUTPUT_KINDS.values()
    ]
    if outputs:
        actions = [
            ConfigValueOption(_SAVE),
            *([ConfigValueOption(_PLACE)] if _find_zone(session) else []),
            *actions,
            ConfigValueOption(_CHANGE),
            ConfigValueOption(_REMOVE),
        ]
    values = await session.form(
        [
            ConfigEntry(key=CONF_ZONE_NAME, type=ConfigEntryType.STRING, value=name or None),
            ConfigEntry(
                key=_ACTION,
                type=ConfigEntryType.STRING,
                value=actions[0].value,
                options=actions,
                expanded_options=True,
            ),
        ],
        step_id="zone" if outputs else "new_zone",
        errors=errors,
        translation_params=[", ".join(output.settings.title for output in outputs)],
    )
    return str(values[CONF_ZONE_NAME]).strip(), str(values[_ACTION])


def _find_zone(session: SetupSession) -> LightControllerProvider | None:
    """Return the running zone, if it has lights that the user may place."""
    user, instance_id = session.context.user, session.context.instance_id
    if user is None or instance_id is None or not has_scope(user, PAGE_SCOPE):
        return None
    zone = cast("LightControllerProvider | None", session.mass.get_provider(instance_id))
    return zone if zone is not None and zone.light_groups else None


async def _place_lights(session: SetupSession) -> None:
    """Offer the page where the user places the lights, until it is open."""
    zone, user = _find_zone(session), session.context.user
    if zone is None or user is None:
        raise OutputError("zone_not_running")
    await session.external_until(
        zone.wait_for_page(), zone.create_page_address(user), step_id="place"
    )


async def _edit(
    session: SetupSession, zone_name: str, action: str, outputs: list[Output[Any]]
) -> list[Output[Any]]:
    """Return the outputs after an action of the menu."""
    kind = OUTPUT_KINDS.get(action.removeprefix(_ADD))
    if kind is not None:
        # the server does not refuse a choice that is shown as disabled
        if not await kind.is_available(session.mass):
            raise OutputError(f"{kind.name}_unavailable")
        new = Output(uuid4().hex[:8], kind, None)
        return [*outputs, await _configure(session, zone_name, new, outputs)]
    if not outputs or action not in (_CHANGE, _REMOVE):
        raise OutputError("no_outputs")
    chosen = await _choose_output(session, action, outputs)
    if action == _REMOVE:
        return [output for output in outputs if output is not chosen]
    changed = await _configure(session, zone_name, chosen, outputs)
    return [changed if output is chosen else output for output in outputs]


async def _choose_output(
    session: SetupSession, action: str, outputs: Sequence[Output[Any]]
) -> Output[Any]:
    """Ask for one of the outputs."""
    by_id = {output.output_id: output for output in outputs}
    values = await session.form(
        [
            ConfigEntry(
                key="output",
                type=ConfigEntryType.STRING,
                value=outputs[0].output_id,
                options=[
                    ConfigValueOption(output_id, title=output.settings.title)
                    for output_id, output in by_id.items()
                ],
                expanded_options=True,
                validate=lambda value: value in by_id,
            )
        ],
        step_id=f"{action}_output",
    )
    return by_id[str(values["output"])]


async def _configure(
    session: SetupSession,
    zone_name: str,
    output: Output[Any],
    outputs: Sequence[Output[Any]],
) -> Output[Any]:
    """Ask for the settings of a new or existing output."""
    kind = output.kind
    others = [o.settings for o in outputs if o.kind is kind and o.output_id != output.output_id]
    elsewhere = [o.settings for o in _stored_outputs(session.mass) if o.kind is kind]
    # what was set up just now comes first: it is newer than what is stored
    known = [o.settings for o in outputs if o.kind is kind] + elsewhere
    settings = await kind.configure(session, output.settings, others, known, zone_name)
    return Output(output.output_id, kind, settings)


def _left_behind(before: Sequence[Output[Any]], after: Sequence[Output[Any]]) -> list[Output[Any]]:
    """Return the old outputs that need cleaning up: removed ones, and some that changed."""
    kept = {output.output_id: output.settings for output in after}
    return [
        output
        for output in before
        if output.output_id not in kept
        or output.kind.leaves_behind(output.settings, kept[output.output_id])
    ]


def _stored_outputs(mass: MusicAssistant) -> list[Output[Any]]:
    """Return the outputs of all zones."""
    domain = (__package__ or "").rpartition(".")[2]
    found: list[Output[Any]] = []
    for config in mass.config.get(CONF_PROVIDERS, {}).values():
        if config["domain"] == domain:
            stored = (config.get("setup_data") or {}).get(CONF_OUTPUTS) or ""
            found += load_outputs(mass.config.decrypt_string(stored))
    return found
