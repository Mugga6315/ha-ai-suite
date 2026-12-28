"""Commands for later and timers: what runs at a set time without the model.

Entries survive a restart; one whose time passed while Home Assistant was down is dropped: nobody asked for it late. The
user is told of a command: what it was to switch off may still be on.
"""

from collections.abc import Callable, Container, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
import json
import logging
import re
from typing import Any, NamedTuple
import uuid

import probatio

from homeassistant.components import conversation
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..announce import async_tell
from ..const import AGENT_PLATFORM, DOMAIN
from ..home import satellite_area
from ..languages import language_of_tag
from ..tools.spec import READ_ONLY, SpecTool, ToolArgs, ToolError, ToolSpec
from ..tools.when import WEEKDAYS, fmt_length, in_words
from .ring import async_ring
from .tools import WrappedTool, lists_unquoted, visible_tools

_LOGGER = logging.getLogger(__name__)

STORAGE_KEY = f"{DOMAIN}.schedule"
STORAGE_VERSION = 1
SCHEDULE_TOOL = "schedule_command"
TIMER_TOOL = "start_timer"
LIST_TOOL = "list_timers_and_commands"
CANCEL_TOOL = "cancel_timer_or_command"
# What an entry does when its time comes: call a tool, or ring.
COMMAND, TIMER = "command", "timer"
# A delay that counts from the command before it in the same call.
PREVIOUS = "previous_command"

# A clock time in minutes does not tell near commands apart: they are said by their delays, unless one runs this late.
CLOCK_FROM = timedelta(minutes=5)
# Names only what the result gives: asked for a clock time that is not there, the model looks up the clock.
SAY_THE_TIMES = (
    "Nothing was done now. Tell the user for every command its {given} as stated here, not as you read the request: a "
    "delay that was misread must be heard."
)
_CLOCK_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")
# A call the model repeats (in the same round or the next) is no second command: same call and asked time, run times
# this close, as rounds are seconds apart and their in_seconds times differ by that much.
SAME_TIME = timedelta(seconds=30)
# The longest delay a timer or command may have, in seconds or as a time.
MAX_DELAY = timedelta(days=366)


@dataclass(frozen=True, slots=True, kw_only=True)
class ScheduledEntry:
    """One entry of the schedule: a tool call for later (kind COMMAND), or a timer that rings (kind TIMER)."""

    id: str
    kind: str
    created: datetime  # UTC
    run_at: datetime  # UTC
    asked: str  # the time as the model gave it: "in_seconds=600", "at=15:30"
    name: str = ""  # a timer's name, may be empty
    tool: str = ""  # a command's tool, by the name the model saw (for the list)
    api_id: str = ""  # the LLM API that provides the tool
    api_tool: str = ""  # the tool's name in that API, by which it is called
    arguments: Mapping[str, Any]
    language: str | None
    device_id: str | None
    user_id: str | None  # who asked; a command runs as them

    def as_stored(self) -> dict[str, Any]:
        """The entry as the storage file holds it."""
        return {
            "id": self.id, "kind": self.kind, "created": self.created.isoformat(), "run_at": self.run_at.isoformat(),
            "asked": self.asked, "name": self.name, "tool": self.tool, "api_id": self.api_id, "api_tool": self.api_tool,
            "arguments": dict(self.arguments), "language": self.language, "device_id": self.device_id,
            "user_id": self.user_id,
        }

    @classmethod
    def from_stored(cls, data: Mapping[str, Any]) -> ScheduledEntry:
        """The entry from the storage file; KeyError, TypeError or ValueError for an entry that cannot be read."""
        run_at, created = _aware(data["run_at"]), _aware(data["created"])
        if data["kind"] not in (COMMAND, TIMER):
            raise ValueError(f"kind {data['kind']} is unknown")
        if not isinstance(data["arguments"], Mapping):
            raise TypeError("arguments are not a mapping")
        return cls(
            id=data["id"], kind=data["kind"], created=created, run_at=run_at, asked=data["asked"], name=data["name"],
            tool=data["tool"], api_id=data["api_id"], api_tool=data["api_tool"], arguments=data["arguments"],
            language=data["language"], device_id=data["device_id"], user_id=data["user_id"],
        )


def _aware(text: str) -> datetime:
    """A stored time; ValueError for one without a time zone."""
    when = dt_util.parse_datetime(text, raise_on_error=True)
    if when.tzinfo is None:
        raise ValueError(f"{text} has no time zone")
    return when


class Schedule:
    """The home's timers and commands for later: stored, each armed for its time, run when it comes.

    It belongs to the integration, not its entry: an entry waiting for its LLM server must not keep a timer from ringing.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Nothing is armed before async_load."""
        self._hass = hass
        self._store: Store[dict[str, list[dict[str, Any]]]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._entries: dict[str, ScheduledEntry] = {}
        self._disarm: dict[str, CALLBACK_TYPE] = {}
        self._listeners: list[Callable[[], None]] = []

    async def async_load(self) -> None:
        """Arm the stored entries still ahead; drop those whose time passed while Home Assistant was down.

        An entry that cannot be read (a hand edit) is dropped with a warning, so it does not fail the setup.
        """
        stored = (await self._store.async_load() or {}).get("entries", [])
        now = dt_util.utcnow()
        for data in stored:
            try:
                entry = ScheduledEntry.from_stored(data)
            except (KeyError, TypeError, ValueError) as err:
                _LOGGER.warning("Dropped a schedule entry that cannot be read: %r (%s)", data, err)
                continue
            if entry.run_at > now:
                self._arm(entry)
            elif entry.kind == COMMAND:
                # A notification, no announcement: Home Assistant may start in the night, after a power cut.
                await _async_tell_failed(self._hass, replace(entry, device_id=None))
        if len(self._entries) < len(stored):
            await self._async_save()

    @callback
    def async_listen(self, changed: Callable[[], None]) -> CALLBACK_TYPE:
        """Call `changed` after every change of the entries; returns the function that stops it."""
        self._listeners.append(changed)
        return lambda: self._listeners.remove(changed)

    @callback
    def async_unload(self) -> None:
        """Disarm every entry and keep it; the stored entries are armed again at the next load.

        Kept, so that one added or cancelled afterwards (a turn still running at the stop) is saved with the rest.
        """
        for disarm in self._disarm.values():
            disarm()
        self._disarm.clear()

    async def async_clear(self) -> None:
        """Disarm and forget every entry, and delete the store: the integration's entry is gone."""
        self.async_unload()
        self._entries.clear()
        self._changed()
        await self._store.async_remove()

    async def async_add(self, entry: ScheduledEntry) -> None:
        """Store `entry` and arm it."""
        self._arm(entry)
        self._changed()
        await self._async_save()

    async def async_cancel(self, entry_id: str) -> None:
        """Disarm and forget the entry with `entry_id`; KeyError for one that is not scheduled."""
        self._disarm.pop(entry_id)()
        del self._entries[entry_id]
        self._changed()
        await self._async_save()

    def pending(self) -> list[ScheduledEntry]:
        """The timers and commands for later, the next one first."""
        return sorted(self._entries.values(), key=lambda entry: entry.run_at)

    def scheduled_like(self, entry: ScheduledEntry, taken: Container[str] = ()) -> ScheduledEntry | None:
        """An entry already scheduled with the same call and asked time, from the same device, for about the same time.

        `taken` holds the ids that are another command's already.
        """
        return next((pending for pending in self._entries.values()
                     if pending.id not in taken and _same_call(pending) == _same_call(entry)
                     and abs(pending.run_at - entry.run_at) <= SAME_TIME), None)

    def tools(self, offered: list[WrappedTool]) -> list[llm.Tool]:
        """The schedule's tools for a model that is `offered` these tools to run later."""
        scheduling = Scheduling(self, {tool.name: tool for tool in offered if tool.api_id is not None})
        return [WrappedTool(SpecTool(spec, scheduling), spec.name) for spec in SPECS]

    def _arm(self, entry: ScheduledEntry) -> None:
        self._entries[entry.id] = entry
        self._disarm[entry.id] = async_track_point_in_utc_time(self._hass, partial(self._due, entry.id), entry.run_at)

    @callback
    def _due(self, entry_id: str, _now: datetime) -> None:
        del self._disarm[entry_id]
        entry = self._entries.pop(entry_id)
        self._changed()
        self._hass.async_create_background_task(self._async_run(entry), f"{DOMAIN} scheduled {entry.kind} {entry.id}")

    async def _async_run(self, entry: ScheduledEntry) -> None:
        """Ring the timer or run the command, already removed from the store: one that fails is not run again."""
        await self._async_save()
        try:
            if entry.kind == TIMER:
                await async_ring(self._hass, entry.id, entry.name, entry.language, entry.device_id)
            else:
                await _async_call(self._hass, entry)
        # Invalid: the tool's arguments changed since the command was stored (a Home Assistant update).
        except (HomeAssistantError, probatio.Invalid) as err:
            _LOGGER.warning("Scheduled %s failed: %s", _described(entry), err)
        except Exception:  # a bug in a tool: logged with the entry, as no caller is left to raise to
            _LOGGER.exception("Scheduled %s failed", _described(entry))
        else:
            return
        if entry.kind == COMMAND:
            await _async_tell_failed(self._hass, entry)

    @callback
    def _changed(self) -> None:
        for changed in list(self._listeners):
            changed()

    async def _async_save(self) -> None:
        await self._store.async_save({"entries": [entry.as_stored() for entry in self.pending()]})


DATA_SCHEDULE: HassKey[Schedule] = HassKey(f"{DOMAIN}_schedule")


async def async_setup_schedule(hass: HomeAssistant) -> None:
    """Load the home's schedule when Home Assistant sets up the integration; disarm it when Home Assistant stops."""
    schedule = Schedule(hass)
    await schedule.async_load()
    hass.data[DATA_SCHEDULE] = schedule

    @callback
    def stop(_event: Event) -> None:
        schedule.async_unload()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)


async def async_remove_schedule(hass: HomeAssistant) -> None:
    """Forget the home's timers and commands and delete their store: the integration's entry is gone.

    Home Assistant removes a disabled entry without setting the integration up first: then only the store is there.
    """
    if (schedule := hass.data.get(DATA_SCHEDULE)) is not None:
        await schedule.async_clear()
    else:
        await Store(hass, STORAGE_VERSION, STORAGE_KEY).async_remove()


@dataclass(frozen=True, slots=True)
class Scheduling:
    """What the schedule's tools work with: the schedule, and the tools a command may call, by the model's names."""

    schedule: Schedule
    tools: Mapping[str, WrappedTool]


async def _async_call(hass: HomeAssistant, command: ScheduledEntry) -> None:
    """Call the command's tool of its LLM API as a model gets it; a HomeAssistantError says why it failed."""
    context = llm.LLMContext(
        platform=AGENT_PLATFORM, context=Context(user_id=command.user_id), language=command.language,
        assistant=conversation.DOMAIN,
        device_id=command.device_id,
    )
    instance = await llm.async_get_api(hass, command.api_id, context)
    tool = next((tool for tool in visible_tools([instance]) if tool.tool.name == command.api_tool), None)
    if tool is None:
        raise HomeAssistantError(f"{command.api_id} no longer has this tool")
    tool_input = llm.ToolInput(tool_name=tool.name, tool_args=dict(command.arguments))
    # Read before the call: a device may become unavailable because the command switched it off.
    unavailable = {state.entity_id for state in hass.states.async_all() if state.state == STATE_UNAVAILABLE}
    result = await tool.async_call(hass, tool_input, context)
    if isinstance(result, llm.ToolResult) and result.error:
        raise HomeAssistantError(str(result.data))
    _raise_if_failed(result.data if isinstance(result, llm.ToolResult) else result, unavailable)


def _raise_if_failed(data: Any, unavailable: Container[str]) -> None:
    """HomeAssistantError for an intent's result that failed, wholly or for some of its targets.

    Home Assistant leaves an unavailable device out and still reports it as done; the command failed when every device
    it was for was in `unavailable`. A result of another shape is another tool's own and says nothing of a failure.
    """
    if not isinstance(data, Mapping):
        return
    failed = _targets(data, "failed")
    reached = [target for target in _targets(data, "success")
               if isinstance(target, Mapping) and target.get("type") == "entity"]
    if reached and all(target.get("id") in unavailable for target in reached):
        failed = [*failed, *reached]
    if data.get("response_type") == "error" or failed:
        names = ", ".join(_target_name(target) for target in failed)
        raise HomeAssistantError(f"failed for {names}" if names else str(data))


def _targets(result: Mapping[str, Any], outcome: str) -> list[Any]:
    """An intent result's targets with this outcome ("success", "failed"); none where the result holds no such list."""
    details = result.get("data")
    targets = details.get(outcome) if isinstance(details, Mapping) else None
    return targets if isinstance(targets, list) else []


def _target_name(target: Any) -> str:
    return str(target.get("name") or target.get("id")) if isinstance(target, Mapping) else str(target)


async def _async_tell_failed(hass: HomeAssistant, command: ScheduledEntry) -> None:
    """Tell the user that the command did not work, where it was asked: nobody else would notice."""
    speech = language_of_tag(command.language or hass.config.language).replies.speech
    time = f"{dt_util.as_local(command.run_at):%H:%M}"
    if target := command.arguments.get("name") or command.arguments.get("area"):
        target = ", ".join(target) if isinstance(target, list) else target
        message = speech["command_failed"].format(target=target, time=time)
    else:
        message = speech["command_failed_untargeted"].format(time=time)
    await async_tell(hass, command.device_id, message, title=speech["command_failed_title"],
                     notification_id=f"{DOMAIN}_command_{command.id}")


async def schedule_command(_hass: HomeAssistant, scheduling: Scheduling, args: ToolArgs, context: llm.LLMContext) -> str:
    """Schedule the commands for later; the answer says when each will run."""
    planned = await _async_plan(scheduling, args["commands"], context)
    entries = [plan.entry for plan in planned]
    if len(entries) == 1:
        listed, closing = [_listed(entries[0])], "Nothing was done now."
    else:
        listed, closing = _planned(args["commands"], entries)
    lines = [f"{'Already scheduled' if plan.already else 'Scheduled'}: {line}"
             for line, plan in zip(listed, planned, strict=True)]
    return "\n".join([*lines, closing])


class Plan(NamedTuple):
    """An entry a call asked for; `already`: it was scheduled before, by the call this one repeats."""

    entry: ScheduledEntry
    already: bool


async def _async_plan(
    scheduling: Scheduling, commands: Sequence[Mapping[str, Any]], context: llm.LLMContext
) -> list[Plan]:
    """Check every command against its tool, then schedule them all: one that does not fit schedules none."""
    planned: list[Plan] = []
    try:
        for asked in commands:
            # Counted from the stored entry: in a repeated call the one before may be scheduled some seconds earlier.
            command = _command(scheduling, asked, planned[-1].entry.run_at if planned else None, context)
            # Looked up before any is added, each entry once: two alike commands of one call are both meant.
            same = scheduling.schedule.scheduled_like(command, taken=[plan.entry.id for plan in planned])
            planned.append(Plan(same or command, same is not None))
    except ToolError as err:
        raise ToolError(f"{err} Nothing was scheduled.", learn=err.learn) from err
    for plan in planned:
        if not plan.already:
            await scheduling.schedule.async_add(plan.entry)
    return planned


async def async_schedule_intents(
    hass: HomeAssistant, schedule: Schedule, intents: list[dict[str, Any]], context: llm.LLMContext
) -> list[Plan]:
    """Schedule Home Assistant intents as a model does with Assist's tools of their names; ToolError if one cannot run.

    `intents`: each a tool, its arguments and in_seconds, counted from the one before it.
    """
    assist = await llm.async_get_api(hass, llm.LLM_API_ASSIST, context)
    scheduling = Scheduling(schedule, {tool.name: tool for tool in visible_tools([assist])})
    commands = [{**asked, "arguments": _tool_arguments(scheduling, asked), "counts_from": PREVIOUS if place else "now"}
                for place, asked in enumerate(intents)]
    return await _async_plan(scheduling, commands, context)


async def async_schedule_while(
    hass: HomeAssistant, schedule: Schedule, intents: list[dict[str, Any]], context: llm.LLMContext
) -> None:
    """The same for intents of which the last ends a while: an earlier end that would cut the new while short goes."""
    planned = await async_schedule_intents(hass, schedule, intents, context)
    if all(plan.already for plan in planned):
        return
    starts = planned[-2].entry.run_at if len(planned) > 1 else dt_util.utcnow()
    for entry in _overtaken_ends(schedule, planned, starts):
        if entry in schedule.pending():  # it may have run while the one before was cancelled
            await schedule.async_cancel(entry.id)


def _overtaken_ends(schedule: Schedule, planned: list[Plan], starts: datetime) -> list[ScheduledEntry]:
    """The commands like the last planned one that would run during its while.

    One that ends a while still ahead stays: without it the device would stay on.
    """
    end, new = planned[-1].entry, {plan.entry.id for plan in planned}
    of_device = [entry for entry in schedule.pending()
                 if entry.kind == COMMAND and entry.id not in new and _target(entry.arguments) == _target(end.arguments)]
    next_start = min((entry.run_at for entry in of_device if entry.tool != end.tool and entry.run_at > end.run_at),
                     default=None)
    return [entry for entry in of_device
            if (entry.tool, entry.arguments) == (end.tool, end.arguments) and entry.run_at > starts
            and (next_start is None or entry.run_at < next_start)]


def _tool_arguments(scheduling: Scheduling, asked: Mapping[str, Any]) -> dict[str, Any]:
    """The intent's slots as arguments of its tool."""
    arguments = dict(asked["arguments"])
    tool = scheduling.tools.get(asked["tool"])
    if tool is not None and "name" in arguments and "domain" not in tool.parameters.schema:
        # The intents take a domain with a name, some of the tools do not. Nothing else is left out: a command without
        # its name would be one for every device.
        arguments.pop("domain", None)
    return arguments


def _command(
    scheduling: Scheduling, asked: Mapping[str, Any], previous: datetime | None, context: llm.LLMContext
) -> ScheduledEntry:
    """The entry for one command of a call, `previous` being when the one before it runs; ToolError if it cannot run."""
    tool = scheduling.tools.get(asked["tool"])
    if tool is None:
        raise ToolError(f"There is no tool '{asked['tool']}'. Give the name of one of your tools.")
    if tool.annotations.read_only:
        raise ToolError(f"{tool.name} only reads, and nobody would hear its answer later: tell the user you cannot.")
    # Checked and stored as the call will run, so a repeat that writes a list as text is still the same call.
    arguments = lists_unquoted(tool.parameters, asked.get("arguments") or {})
    try:
        tool.parameters(arguments)
    except probatio.Invalid as err:
        raise ToolError(f"The arguments do not fit {tool.name}: {err}.") from err
    assert tool.api_id is not None  # Scheduling.tools holds only tools of an API
    counted_from = previous if asked.get("counts_from") == PREVIOUS else None
    return ScheduledEntry(
        id=uuid.uuid4().hex[:6], kind=COMMAND, created=dt_util.utcnow(), run_at=_run_at(asked, counted_from),
        asked=_asked(asked) + (f" from {PREVIOUS}" if counted_from else ""), tool=tool.name, api_id=tool.api_id,
        api_tool=tool.tool.name, arguments=arguments, language=context.language, device_id=context.device_id,
        user_id=_user_id(context),
    )


async def start_timer(_hass: HomeAssistant, scheduling: Scheduling, args: ToolArgs, context: llm.LLMContext) -> str:
    """Start a timer that rings where it was set."""
    timer, started = await async_start_timer(scheduling.schedule, args, context)
    said = "Timer started" if started else "Already running"
    return f"{said}: rings {_when(timer)} ({time_left(timer)} left), id {timer.id}."


async def async_start_timer(
    schedule: Schedule, args: ToolArgs, context: llm.LLMContext
) -> tuple[ScheduledEntry, bool]:
    """The timer the tool's arguments ask for, and whether it was started now: a repeat gets the one that runs."""
    timer = ScheduledEntry(
        id=uuid.uuid4().hex[:6], kind=TIMER, created=dt_util.utcnow(), run_at=_run_at(args), asked=_asked(args),
        name=(args.get("name") or "").strip(), arguments={}, language=context.language, device_id=context.device_id,
        user_id=_user_id(context),
    )
    if (same := schedule.scheduled_like(timer)) is not None:
        return same, False
    await schedule.async_add(timer)
    return timer, True


async def list_timers_and_commands(
    hass: HomeAssistant, scheduling: Scheduling, _args: ToolArgs, context: llm.LLMContext
) -> str:
    """Every timer and command for later, the next one first, with the time left and where it was set."""
    pending = scheduling.schedule.pending()
    if not pending:
        return "No timers are running and no commands are scheduled."
    return "\n".join(f"{_listed(entry)}, {_where(hass, entry, context.device_id)}" for entry in pending)


async def cancel_timer_or_command(
    _hass: HomeAssistant, scheduling: Scheduling, args: ToolArgs, _context: llm.LLMContext
) -> str:
    """Cancel the timer or command with the given id."""
    try:
        await scheduling.schedule.async_cancel(args["id"])
    except KeyError as err:
        raise ToolError(f"Nothing with id '{args['id']}' is scheduled. Call {LIST_TOOL} for the ids.") from err
    return f"Cancelled {args['id']}."


def _user_id(context: llm.LLMContext) -> str | None:
    return context.context.user_id if context.context else None


def _same_call(entry: ScheduledEntry) -> tuple:
    """What two entries share when one repeats the other."""
    # The device counts: the same timer asked on two satellites is two timers, each ringing in its own room.
    return (entry.kind, entry.name, entry.api_id, entry.api_tool, entry.arguments, entry.asked, entry.device_id)


def _described(entry: ScheduledEntry) -> str:
    """The entry for the log: a timer by its id and name, a command by its call."""
    if entry.kind == TIMER:
        return f"timer {entry.id} {entry.name!r}"
    return f"{entry.tool} {_arguments(entry)}"


def _listed(command: ScheduledEntry) -> str:
    if command.kind == TIMER:
        named = f" '{command.name}'" if command.name else ""
        return f"id {command.id}: timer{named}, rings {_when(command)} ({time_left(command)} left)"
    return f"id {command.id}: {_when(command)} ({time_left(command)} left), {command.tool} {_arguments(command)}"


def _planned(asked: list[Mapping[str, Any]], commands: list[ScheduledEntry]) -> tuple[list[str], str]:
    """Several commands of a call, numbered, each with its time as the reply says it, and what to do with the times.

    The times are the stored ones, so a delay the model misread shows.
    """
    # For all or for none: beside a command with a clock time the model makes one up for a command without.
    by_clock = any(
        "at" in given or command.run_at - commands[0].created >= CLOCK_FROM
        for given, command in zip(asked, commands, strict=True)
    )
    lines = []
    for place, (given, command) in enumerate(zip(asked, commands, strict=True)):
        said = [] if "at" in given else [_delay(commands, place, given.get("counts_from") == PREVIOUS)]
        said += [_clock(command.run_at)] if by_clock else []
        lines.append(f"{place + 1}. {command.tool} {_arguments(command)}, id {command.id}: {', '.join(said)}")
    times = ["delay"] * any("at" not in given for given in asked) + ["clock time"] * by_clock
    return lines, SAY_THE_TIMES.format(given=" and ".join(times))


def _delay(commands: list[ScheduledEntry], place: int, after_previous: bool) -> str:
    """How long after now a command runs, or after the one before it: the one it counts from or its device's last."""
    command = commands[place]
    before = place - 1 if place and after_previous else next(
        (number for number in reversed(range(place)) if _target(commands[number].arguments) == _target(command.arguments)), None
    )
    if before is None or commands[before].run_at > command.run_at:
        return f"in {in_words(command.run_at - command.created)}"
    return f"{in_words(command.run_at - commands[before].run_at)} " + (
        "later" if before == place - 1 else f"after command {before + 1}"
    )


def _target(arguments: Mapping[str, Any]) -> list[Any]:
    """What an intent's arguments say it acts on."""
    return [arguments.get(key) for key in ("name", "area", "floor")]


def _clock(when: datetime) -> str:
    """The local clock time in minutes: "at 18:30", "tomorrow at 06:30", "on Saturday 2030-01-19 at 06:30"."""
    local = dt_util.as_local(when)
    days = (local.date() - dt_util.now().date()).days
    day = {0: "", 1: "tomorrow "}.get(days, f"on {WEEKDAYS[local.weekday()]} {local:%Y-%m-%d} ")
    return f"{day}at {local:%H:%M}"


def _where(hass: HomeAssistant, entry: ScheduledEntry, asking_device: str | None) -> str:
    """Where the entry was set, as the asking device sees it."""
    if entry.device_id is None:
        return "set in a chat"
    area = satellite_area(hass, entry.device_id)
    if entry.device_id == asking_device:
        return f"set here ({area})" if area else "set here"
    return f"set in {area}" if area else "set on another device"


def time_left(command: ScheduledEntry) -> str:
    """The time until the entry runs: "1 h 5 min 3 s", "45 s"."""
    return fmt_length(command.run_at - dt_util.utcnow())


def _run_at(args: Mapping[str, Any], counted_from: datetime | None = None) -> datetime:
    """The UTC time the entry runs, from exactly one of in_seconds (counted from now or `counted_from`) and at."""
    if ("in_seconds" in args) == ("at" in args):
        raise ToolError("Give exactly one of in_seconds and at. What is to happen now is a call of its own tool.")
    if "in_seconds" in args:
        run_at = (counted_from or dt_util.utcnow()) + timedelta(seconds=args["in_seconds"])
    else:
        run_at = dt_util.as_utc(_clock_time(args["at"]))
    if run_at - dt_util.utcnow() > MAX_DELAY:
        raise ToolError(f"'{_asked(args)}' is more than {MAX_DELAY.days} days ahead.")
    return run_at


def _asked(args: Mapping[str, Any]) -> str:
    """The time as the model gave it."""
    return f"in_seconds={args['in_seconds']}" if "in_seconds" in args else f"at={args['at']}"


def _clock_time(text: str) -> datetime:
    """HH:MM the next time it comes, today or tomorrow; a date and time as given, if still ahead."""
    now = dt_util.now()
    if match := _CLOCK_TIME.match(text.strip()):
        hour, minute = int(match[1]), int(match[2])
        if hour > 23 or minute > 59:
            raise ToolError(f"'{text}' is not a time of day.")
        today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return today if today > now else today + timedelta(days=1)
    try:
        parsed = dt_util.parse_datetime(text.strip())
    except ValueError:  # well formed, but no such day: 2030-02-30
        parsed = None
    if parsed is None:
        raise ToolError(f"Could not read the time '{text}'. Use HH:MM or YYYY-MM-DDTHH:MM.")
    when = dt_util.as_local(parsed) if parsed.tzinfo is None else parsed
    if when <= now:
        raise ToolError(f"{when:%Y-%m-%d %H:%M} has already passed.")
    return when


def _when(command: ScheduledEntry) -> str:
    local = dt_util.as_local(command.run_at)
    return f"{WEEKDAYS[local.weekday()]} {local:%Y-%m-%d %H:%M:%S}"


def _arguments(command: ScheduledEntry) -> str:
    return json.dumps(dict(command.arguments), ensure_ascii=False, sort_keys=True)


_IN_SECONDS = probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=int(MAX_DELAY.total_seconds())))
_AT_DESCRIPTION = "Local time HH:MM, the next time it comes; YYYY-MM-DDTHH:MM for another day"

_COMMAND = probatio.Schema({
    probatio.Required("tool", description="The tool to call later, by its name"): str,
    probatio.Optional("arguments", description="The tool's arguments, as you would give them now"): dict,
    probatio.Optional("in_seconds", description=(
        "The delay in seconds, as the user says it: 10 minutes is 600"
    )): _IN_SECONDS,
    probatio.Optional("counts_from", description=(
        f"What the delay counts from. {PREVIOUS}: said after an earlier command ('and off again after 2 minutes', '2 "
        "minutes later'). now: said from now ('in 2 minutes')"
    )): probatio.In(["now", PREVIOUS]),
    probatio.Optional("at", description=_AT_DESCRIPTION): str,
})

SPECS: tuple[ToolSpec[Scheduling], ...] = (
    ToolSpec(
        name=SCHEDULE_TOOL,
        description=(
            "Run a command later instead of now: after a delay or at a clock time ('turn off the TV in 30 minutes', "
            "'turn on the fan at 15:30', a sleep timer). Give the commands in the order they run, all of one request "
            "in one call; each with the tool you would call now, its arguments, and either in_seconds with "
            "counts_from, or at. Give each delay as the user says it, the times are added up for you: 'on in 10 "
            f"seconds and off again after 2 minutes' is 10 from now, then 120 from {PREVIOUS}. What runs now stays out "
            "of here: 'turn on the fan for 10 minutes' is the fan's own tool now, and in here its off command alone, "
            "600 seconds from now. Nothing runs now: tell the user when it will run."
        ),
        parameters=probatio.Schema({
            probatio.Required("commands", description="The commands for later, in the order they run"): probatio.All(
                [_COMMAND], probatio.Length(min=1)
            ),
        }),
        run=schedule_command,
    ),
    ToolSpec(
        name=TIMER_TOOL,
        description=(
            "Start a timer: when it ends, it rings where the user asked ('Stell einen Timer auf 5 Minuten', 'a pasta "
            "timer for 8 minutes'). Give exactly one of in_seconds or at, and the timer's name if the user gives one. "
            f"A device to switch later is {SCHEDULE_TOOL}, not a timer."
        ),
        parameters=probatio.Schema({
            probatio.Optional("in_seconds", description="Seconds from now: 5 minutes is 300"): _IN_SECONDS,
            probatio.Optional("at", description=_AT_DESCRIPTION): str,
            probatio.Optional("name", description="The timer's name, if the user gives one ('Pasta')"): str,
        }),
        run=start_timer,
    ),
    ToolSpec(
        name=LIST_TOOL,
        description=(
            "The running timers and the commands scheduled for later, the next one first, each with its id, when it "
            "ends and the time left: for 'how long is left on the timer' too. When the user asks what is planned or "
            "scheduled, call this as well as the calendar: they may mean either. Each entry says where it was set, "
            "'here' being the device the user speaks to: for 'the timer' without more, take the one set here."
        ),
        parameters=probatio.Schema({}),
        run=list_timers_and_commands,
        annotations=READ_ONLY,
    ),
    ToolSpec(
        name=CANCEL_TOOL,
        description=f"Cancel a timer or a command scheduled for later, by the id {LIST_TOOL} gives.",
        parameters=probatio.Schema({probatio.Required("id"): str}),
        run=cancel_timer_or_command,
    ),
)
