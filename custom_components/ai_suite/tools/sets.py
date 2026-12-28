"""AI Suite's tool sets: each one a subentry a home adds or removes, with its tools, its form and its status check."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigSubentryData,
    ConfigSubentryFlow,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from ..settings_flow import SettingsForm, settings_flow
from . import calendar, emby, history
from .spec import RecordFailure

SUBENTRY_HISTORY = "history"
SUBENTRY_CALENDAR = "calendar"
SUBENTRY_EMBY = "emby"


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolSet:
    """One tool set: its subentry's form, its tools, and what keeps it from working (for its status light).

    `with_entry`: AI Suite adds the set when it is set up; the home can remove it.
    """

    form: SettingsForm
    build: Callable[[HomeAssistant, ConfigEntry, Mapping[str, Any], RecordFailure | None], list[llm.Tool]]
    problem: Callable[[HomeAssistant, dict], Awaitable[str | None]] | None = None
    with_entry: bool = False


async def _nothing_to_check(_hass: HomeAssistant, _data: dict) -> str | None:
    return None


TOOL_SETS = {
    SUBENTRY_HISTORY: ToolSet(
        form=SettingsForm(
            subentry_type=SUBENTRY_HISTORY, title="History", fields=history.subentry_schema, check=_nothing_to_check,
            for_agents=True,
        ),
        build=history.build,
        problem=history.async_problem,
        with_entry=True,
    ),
    SUBENTRY_CALENDAR: ToolSet(
        form=SettingsForm(
            subentry_type=SUBENTRY_CALENDAR,
            title="Calendar",
            fields=calendar.subentry_schema,
            check=calendar.async_check_default_calendar,
            for_agents=True,
        ),
        build=calendar.build,
        with_entry=True,
    ),
    SUBENTRY_EMBY: ToolSet(
        form=SettingsForm(
            subentry_type=SUBENTRY_EMBY, title="Emby", fields=emby.subentry_schema, check=emby.async_validate,
            for_agents=True,
        ),
        build=emby.build,
        problem=emby.async_validate,
    ),
}


def subentry_flows() -> dict[str, type[ConfigSubentryFlow]]:
    """The add and change dialogs of the tool sets, by subentry type."""
    return {subentry_type: settings_flow(tool_set.form) for subentry_type, tool_set in TOOL_SETS.items()}


def created_with_entry() -> list[ConfigSubentryData]:
    """The tool sets a new AI Suite entry starts with."""
    # Plain dicts: the UI's flow view turns the created entry, subentries included, into JSON; a MappingProxyType has
    # no JSON form.
    return [
        ConfigSubentryData(data={}, subentry_type=subentry_type, title=tool_set.form.title, unique_id=None)
        for subentry_type, tool_set in TOOL_SETS.items()
        if tool_set.with_entry
    ]
