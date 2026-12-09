"""A repair issue for areas that hold none of the devices named after them.

The decision model answers such an area for a request that names it, and finds no device there.
"""

from collections.abc import Iterable, Mapping
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.start import async_at_started

from .const import DOMAIN, SUBENTRY_CONVERSATION
from .decider.decision import Candidate
from .decider.form import devices_for_form
from .decider.household import Household
from .decider.settings import DeciderSettings
from .home import area_aliases, exposed_candidates

_LOGGER = logging.getLogger(__name__)

ISSUE = "area_without_its_devices"
# Registry changes come in bursts (a device moved with its entities): at most one check in this time.
SETTLE_SECONDS = 10
# Devices the issue names per area.
MAX_NAMED = 3


def devices_named_after_empty_areas(
    devices: Iterable[Candidate], areas: Mapping[str, list[str]]
) -> dict[str, list[Candidate]]:
    """Per area that holds none of the devices: those that carry its name or one of its aliases in theirs."""
    devices = list(devices)
    held = {device.area for device in devices}
    found = {}
    for area, aliases in areas.items():
        if area not in held and (named := [device for device in devices if _carries(device, (area, *aliases))]):
            found[area] = named
    return found


def _carries(device: Candidate, area_names: Iterable[str]) -> bool:
    """Whether the device's name or one of its aliases holds one of the area's names as a word."""
    own = (device.name, *device.aliases)
    return any(re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) for name in area_names for text in own)


@callback
def async_setup_home_check(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Keep the repair issue up to date while the entry is loaded and one of its agents uses the decision model."""
    agents = entry.get_subentries_of_type(SUBENTRY_CONVERSATION)
    if not any(DeciderSettings.from_subentry(agent.data).enabled for agent in agents):
        ir.async_delete_issue(hass, DOMAIN, ISSUE)
        return

    @callback
    def check(_hass: HomeAssistant | None = None) -> None:
        devices = devices_for_form(exposed_candidates(hass, Household())).values()
        found = devices_named_after_empty_areas(devices, area_aliases(hass, Household()))
        if not found:
            ir.async_delete_issue(hass, DOMAIN, ISSUE)
            return
        ir.async_create_issue(
            hass, DOMAIN, ISSUE, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=ISSUE,
            translation_placeholders={"areas": "\n".join(_line(area, named) for area, named in found.items())},
        )

    debouncer = Debouncer(hass, _LOGGER, cooldown=SETTLE_SECONDS, immediate=False, function=check)

    @callback
    def changed(_event: Event[Any]) -> None:
        # Before the start the entities are not all there: the check at the start reads the whole home.
        if hass.state is CoreState.running:
            debouncer.async_schedule_call()

    entry.async_on_unload(async_at_started(hass, check))
    entry.async_on_unload(hass.bus.async_listen(ar.EVENT_AREA_REGISTRY_UPDATED, changed))
    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, changed))
    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, changed))
    entry.async_on_unload(debouncer.async_shutdown)
    # A disabled or unloaded entry checks nothing, so its issue would go stale.
    entry.async_on_unload(lambda: async_forget_home_check(hass))


@callback
def async_forget_home_check(hass: HomeAssistant) -> None:
    """Delete the repair issue: the integration's entry is gone."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE)


def _line(area: str, named: list[Candidate]) -> str:
    """One area of the issue's text: its name, the first devices named after it and where each is."""
    shown = ", ".join(f"{device.name} ({device.area or 'no area'})" for device in named[:MAX_NAMED])
    more = f" and {len(named) - MAX_NAMED} more" if len(named) > MAX_NAMED else ""
    return f"- {area}: {shown}{more}"
