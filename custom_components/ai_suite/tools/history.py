"""The History set: the get_history tool, an entity's state changes from HA's recorder, and get_statistics beside it."""

from collections.abc import Mapping
from datetime import datetime, timedelta
import logging
from typing import Any, NamedTuple, cast

import probatio

from homeassistant.components import recorder
from homeassistant.components.recorder import history
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import llm, selector
from homeassistant.util import dt as dt_util

from .entity_lookup import entities_meant, exists, only_one, titled, unknown_entity
from .spec import READ_ONLY, RecordFailure, ToolArgs, ToolError, ToolSpec, spec_tools
from .statistics import GET_STATISTICS
from .when import asked_range, cut_label, day_text, fmt_length, moment_text, range_text

_LOGGER = logging.getLogger(__name__)

CONF_UNEXPOSED = "unexposed_entities"
DEFAULT_UNEXPOSED = True

MAX_HISTORY_ROWS = 40
MAX_HISTORY_DAYS = 40
# More different states than this are no modes to count and time.
MAX_COUNTED_STATES = 8

_NO_STATE = (STATE_UNAVAILABLE, STATE_UNKNOWN)
# What a user sets on a device whose state is only its mode, and how the answer names it.
_SETTINGS = {
    "climate": {"temperature": "set to", "target_temp_low": "from", "target_temp_high": "to"},
    "water_heater": {"temperature": "set to"},
    "humidifier": {"humidity": "set to"},
}


class Stay(NamedTuple):
    """A time the entity was in one state, in UTC; `became`: it changed to it then."""

    state: str
    start: datetime
    end: datetime
    became: bool


async def get_history(hass: HomeAssistant, unexposed: bool, args: ToolArgs, _context: llm.LLMContext) -> str:
    """Answer from the entity's recorded state changes; `unexposed`: unexposed entities may be read."""
    given = args["entity_id"]
    entity_id = only_one(hass, given, entities_meant(hass, given, unexposed))
    try:
        start, end = asked_range(args)
    except ValueError as err:
        raise ToolError(str(err), learn=True) from err

    instance = recorder.get_instance(hass)
    changes = await instance.async_add_executor_job(_recorded_changes, hass, start, end, entity_id)
    if not changes and not exists(hass, entity_id):
        raise unknown_entity(hass, given)
    kept_since = dt_util.now() - timedelta(days=instance.keep_days)
    if not changes and end <= kept_since:
        raise ToolError(
            f"State history only goes back {instance.keep_days} days on this system; older changes are purged. For "
            "longer ranges use get_statistics, which reads long-term statistics."
        )
    lines = [f"{titled(hass, entity_id)} | {range_text(start, end)} local"]
    if start < kept_since:
        lines.append(f"note: states are kept for {instance.keep_days} days (measured values longer: get_statistics)")
    return "\n".join([*lines, *(changes or [_nothing_recorded(hass, entity_id, start)])])


SPECS: tuple[ToolSpec[bool], ...] = (
    GET_STATISTICS,
    ToolSpec(
        name="get_history",
        description=(
            "Look up when an entity changed state: when a door was last opened, how "
            "often or how long a light was on, what the thermostat was set to this "
            "morning. Give the entity_id, or the entity's name as the live context "
            "shows it, and the time range. Only recent history is kept (the recorder purges older data), so for "
            "anything beyond that use get_statistics instead."
        ),
        parameters=probatio.Schema(
            {
                probatio.Required("entity_id"): str,
                probatio.Required("start"): str,
                probatio.Optional("end"): str,
            }
        ),
        run=get_history,
        annotations=READ_ONLY,
    ),
)


def build(
    hass: HomeAssistant, _entry: ConfigEntry, data: Mapping[str, Any], record_failure: RecordFailure | None
) -> list[llm.Tool]:
    """The History tools; none while the recorder does not run."""
    if "recorder" not in hass.config.components:
        _LOGGER.warning("the recorder is not running: the History tools are off")
        return []
    return spec_tools(SPECS, data.get(CONF_UNEXPOSED, DEFAULT_UNEXPOSED), record_failure)


def subentry_schema(data: dict) -> dict:
    """The History set's form: whether its tools may read entities not exposed to voice assistants."""
    return {
        probatio.Required(CONF_UNEXPOSED, default=data.get(CONF_UNEXPOSED, DEFAULT_UNEXPOSED)): selector.BooleanSelector()
    }


async def async_problem(hass: HomeAssistant, _data: Mapping[str, Any]) -> str | None:
    """What keeps the History tools from working, for the set's status light."""
    return None if "recorder" in hass.config.components else "the recorder is not running"


def _changes(entity_id: str, states: list[State], start: datetime, end: datetime) -> list[str]:
    """What the entity was at first, how often and how long it was in each state, and its latest changes."""
    settings = _SETTINGS.get(entity_id.partition(".")[0], {})
    states = _changed(states, settings)
    first, changes = states[0], states[1:]
    was = _shown(first, settings)
    # The recorder dates the state the window begins with to the window's start.
    known = first.last_updated <= start
    since = f"first recorded state, at {moment_text(first.last_updated)}: {was} (what was before is unknown)"
    lines = [f"at the start: {was}" if known else since]
    if not changes:
        return [*lines, f"no changes: {was} the whole time" if known else f"no changes since then: {was}"]
    stays = _stays(states, end)
    if summary := _summary(stays):
        lines.append(summary)
    lines += _per_day(stays, end)
    shown = changes[-MAX_HISTORY_ROWS:]
    left_out = f", those before {moment_text(shown[0].last_updated)} not listed" if len(shown) < len(changes) else ""
    lines.append(f"changes ({len(changes)}{left_out}):")
    last_known, before = None, None
    for place, state in enumerate(states):
        now = _shown(state, settings)
        if place >= len(states) - len(shown):
            again = " again, as before" if before in _NO_STATE and now == last_known else ""
            lines.append(f"  {moment_text(state.last_updated, seconds=True)}: {now}{again}")
        last_known, before = last_known if state.state in _NO_STATE else now, state.state
    return lines


def _changed(states: list[State], settings: Mapping[str, str]) -> list[State]:
    """The states that differ from the one before in their state or in what the user set."""
    changed, before = [], None
    for state in states:
        if (now := _shown(state, settings)) != before:
            changed.append(state)
            before = now
    return changed


def _shown(state: State, settings: Mapping[str, str]) -> str:
    """The state, with what the user set on the device: "heat, set to 21"."""
    if not settings:
        return state.state
    parts = [f"{name} {value}" for key, name in settings.items() if (value := state.attributes.get(key)) is not None]
    return f"{state.state}, {' '.join(parts)}" if parts else state.state


def _stays(states: list[State], end: datetime) -> list[Stay]:
    """The states as the times the entity was in them, the last one up to `end`."""
    stays = []
    last_known = None
    # Home Assistant's own times are UTC.
    since = [state.last_updated for state in states]
    for state, start, until in zip(states, since, [*since[1:], dt_util.as_utc(end)], strict=True):
        # Coming back from unavailable in the same state is no change of the device.
        known = state.state not in _NO_STATE
        became = known and last_known not in (None, state.state)
        stays.append(Stay(state.state, start, until, became))
        last_known = state.state if known else last_known
    return stays


def _per_day(stays: list[Stay], end: datetime) -> list[str]:
    """The summary of each local day the stays touch, the latest MAX_HISTORY_DAYS; nothing for a single day."""
    day = dt_util.start_of_local_day(dt_util.as_local(stays[0].start))
    days: list[tuple[datetime, list[Stay]]] = [(day, [])]
    midnight = dt_util.as_utc(_next_day(day))  # UTC: a day the clock changes has its own hours
    for whole in stays:
        stay = whole
        while stay.end > midnight:
            if stay.start < midnight:
                days[-1][1].append(stay._replace(end=midnight))
                stay = stay._replace(start=midnight, became=False)
            day = _next_day(day)
            days.append((day, []))
            midnight = dt_util.as_utc(_next_day(day))
        days[-1][1].append(stay)
    if len(days) == 1:
        return []
    shown = days[-MAX_HISTORY_DAYS:]
    lines = [f"per day{f' (the latest {len(shown)})' if len(shown) < len(days) else ''}:"]
    for day, within in shown:
        first, last = within[0].start, within[-1].end
        label = cut_label(day_text(day), first if first > day else None, end if last < _next_day(day) else None)
        lines.append(f"  {label}: {_summary(within) or f'{sum(stay.became for stay in within)} changes'}")
    return lines


def _next_day(day: datetime) -> datetime:
    """The local midnight after `day`, a local midnight."""
    return dt_util.start_of_local_day(day.date() + timedelta(days=1))


def _summary(stays: list[Stay]) -> str:
    """A number's lowest and highest, else how often and how long each state; "" for too many states."""
    if numbers := _numbers(stays):
        low, high = min(numbers, key=numbers.__getitem__), max(numbers, key=numbers.__getitem__)
        return (f"lowest: {stays[low].state} at {moment_text(stays[low].start)}, "
                f"highest: {stays[high].state} at {moment_text(stays[high].start)}")
    lasted: dict[str, timedelta] = {}
    times: dict[str, int] = {}
    for stay in stays:
        lasted[stay.state] = lasted.get(stay.state, timedelta()) + (stay.end - stay.start)
        times[stay.state] = times.get(stay.state, 0) + stay.became
    if len(lasted) > MAX_COUNTED_STATES:
        return ""
    return "; ".join(
        f"{f'became {name} {times[name]}x' if times[name] else name}, {fmt_length(length)} in all"
        for name, length in lasted.items()
    )


def _numbers(stays: list[Stay]) -> dict[int, float]:
    """The value of each known state by its place, when all of them are numbers; else nothing."""
    try:
        return {place: float(stay.state) for place, stay in enumerate(stays) if stay.state not in _NO_STATE}
    except ValueError:
        return {}


def _nothing_recorded(hass: HomeAssistant, entity_id: str, start: datetime) -> str:
    """What holds without a recorded state: the state now, if it is older than the window; else nothing is known."""
    state = hass.states.get(entity_id)
    if state is None:
        return "Nothing is recorded, and it has no state now: whether it changed is unknown."
    if state.last_changed <= start:
        return f"no changes: {state.state} since {moment_text(state.last_changed)}"
    return (
        f"Nothing is recorded in this range, so whether it changed is unknown (it may be excluded from the recorder). "
        f"It is {state.state} now, since {moment_text(state.last_changed)}."
    )


def _recorded_changes(hass: HomeAssistant, start: datetime, end: datetime, entity_id: str) -> list[str]:
    """The answer's lines on the recorded states, [] without any; a power sensor may have 100,000 of them."""
    states = _history(hass, start, end, entity_id)
    return _changes(entity_id, states, start, end) if states else []


def _history(hass: HomeAssistant, start: datetime, end: datetime, entity_id: str) -> list[State]:
    """The state the window begins with, dated to its start, and every change in it."""
    if entity_id.partition(".")[0] in _SETTINGS:  # a changed setting changes only the attributes
        states = history.get_significant_states(hass, start, end, [entity_id])
        return cast(list[State], states.get(entity_id, []))
    return history.state_changes_during_period(hass, start, end, entity_id, no_attributes=True).get(entity_id, [])
