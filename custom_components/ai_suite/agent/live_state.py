"""The state of the home's devices, sent with a request that asks for it: the model answers without a round to read it."""

from collections import defaultdict
from typing import Any

from homeassistant.components.homeassistant.llm import async_get_exposed_entities
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, HomeAssistant
from homeassistant.helpers import llm

# HA's tool that reads the same. An agent without it (the user left it out, or its tool of that name is another
# integration's and reads another home) gets no states either.
LIVE_CONTEXT_TOOL = "GetLiveContext"
# Up to 2,000 tokens: even a slow server reads them faster than it answers the round they save.
MAX_CHARACTERS = 5000
# True in every round of the turn, also after an action.
_HEAD = ("State of every device {where} (without scenes, buttons and events), read with {tool} when this request came "
         "in, so no need to call it for these unless something changed since:")
_IN_THE_HOME, _NO_ROOM = "in the home", "In no room"
# Their state is when they last ran.
_WITHOUT_STATE = frozenset({"button", "event", "input_button", "scene"})


def live_state(hass: HomeAssistant, tools: llm.APIInstance | None, room: str | None) -> str | None:
    """The state of the exposed devices in the `room` asked about, of all of them without one; None when too long.

    Whole rooms or the whole home, never a pick by the request's words: a model takes the list for all there is.
    """
    tool = _live_context_tool(tools) if tools is not None else None
    if tools is None or tool is None:
        return None
    rooms: dict[str, list[str]] = defaultdict(list)
    for device in async_get_exposed_entities(hass, tools.llm_context.assistant or "").values():
        if device["domain"] not in _WITHOUT_STATE:
            rooms[device.get("areas", _NO_ROOM)].append(_line(device))
    if room is not None:
        rooms = {names: lines for names, lines in rooms.items() if room in names.split(", ")}
    if not rooms:
        return None
    listed = [_HEAD.format(where=_IN_THE_HOME if room is None else f"in {room}", tool=tool)]
    for names, lines in rooms.items():
        listed += [f"{names}:", *lines]
    text = "\n".join(listed)
    return text if len(text) <= MAX_CHARACTERS else None


def _live_context_tool(tools: llm.APIInstance) -> str | None:
    """The name the agent's tools have Home Assistant's own live context tool under; None without it."""
    return next((tool.name for tool in tools.tools
                 if tool.integration == HOMEASSISTANT_DOMAIN and tool.name.endswith(LIVE_CONTEXT_TOOL)), None)


def _line(device: dict[str, Any]) -> str:
    """A device by the names, state and units HA's tool gives, on one line: as the tool's YAML it is twice as long."""
    attributes = {name: value for name, value in device.get("attributes", {}).items() if value is not None}
    unit = attributes.pop("unit_of_measurement", None)
    kind = ", ".join(part for part in (device["domain"], attributes.pop("device_class", None)) if part)
    state = f"{device['state']} {unit}" if unit else device["state"]
    details = "".join(f", {name} {value}" for name, value in attributes.items())
    return f"- {device['names']} ({kind}): {state}{details}"
