"""A filled form checked and turned into what code does."""

from dataclasses import dataclass, replace
import re
from typing import Any

from ..languages import alternatives, pattern
from .calendar import CALENDAR, looks_back
from .changes import CHANGED, can_make
from .covers import DOORS, SHADES, may_be_a_door
from .decision import (
    COLOUR,
    SPEED,
    Candidate,
    RoomGroup,
    Target,
    lights_in,
    only_of_its_kind,
    parse_brightness,
    spelled_out,
)
from .directions import (
    SOUND_ACTIONS,
    colour_said,
    direction_said,
    only_a_colour,
    says_a_direction,
    says_the_opposite,
    sound_said,
    wants_more_than_a_switch,
    without,
)
from .domains import READABLE
from .doors import check_door_is_named, check_every_word_is_known, opens_to_others
from .follow_up import asks_for_the_light, gives_a_level, names_nothing
from .forecast import FORECAST
from .form import (
    ACTIONS,
    CHAT,
    MEDIA_DOMAINS,
    NO_ACTION,
    NO_DEVICE,
    NO_ROOM,
    OTHER_ROOM,
    PLAY,
    READ,
    REMEMBER_HANDOFF,
    ROOM_ACTIONS,
    SENSOR_DOMAINS,
    STOP_WORDS,
    Action,
    Form,
)
from .later import Timed
from .levels import says_a_comparative
from .lists import LIST_ACTIONS
from .locks import lock_action, lock_direction
from .media import Media, forbids_playing
from .memory import REMEMBER
from .naming import (
    LIGHT_WORDS,
    is_a_light,
    named_best_by,
    named_better_than,
    named_only_by,
    named_without_room,
    names,
    names_a_light_kind,
    says_only_light,
    shares_a_word,
)
from .orders import forbids, only_asks, orders, without_degree
from .past import DAY, NO_STATISTIC, PAST
from .quantities import AIR_QUALITY, measures, quantities_in, quantity_in
from .timer import TIMER, timer_seconds
from .turn import HandOff, target_slots

# Quantities measured home-wide, not per room: a read naming one that no device of the home measures is answered as
# missing; handed off, a text model may make a value up.
HOME_QUANTITIES = {
    "battery": pattern(lambda language: language.reads.battery),
}
# A read is one device's current state. It cannot answer for many devices or about the past.
_MANY = pattern(lambda language: language.reads.many)
_STOPS = frozenset({"stop", "pause"})
# A question about outdoors is answered by the weather or an outdoor device, not by a room's sensor.
_OUTDOOR = pattern(lambda language: language.reads.outdoors)
# A follow-up without its own room means the previous turn's room, which the decider does not carry over.
_FOLLOW_UP = re.compile(
    rf"^\s*(?:{alternatives(lambda language: language.reads.follow_up_opener)},?\s*)?"
    rf"{alternatives(lambda language: language.reads.follow_up_and)}"
    rf"|{alternatives(lambda language: language.reads.there)}",
    re.IGNORECASE,
)
# An amount so far is read from a total (energy, kWh), a rate now from a power device (W): a home with only one of
# them must not answer the other question with it.
_SO_FAR = pattern(lambda language: language.reads.so_far)
_NOW = pattern(lambda language: language.reads.now)
# A question for the time something happened: statistics hold values, not times.
_WHEN = pattern(lambda language: f"{language.time.when}|{language.time.time_question}")
_PAST = pattern(lambda language: f"{language.time.when}|{language.time.past}")
# A question for a reason: a device's state or its past does not answer it, what the home lacks still does.
_WHY = pattern(lambda language: language.reads.why)


@dataclass(frozen=True, slots=True)
class Command:
    """What HA runs: an intent with its slots on one device."""

    action: str
    intent: str
    target: Target
    slots: dict[str, Any]
    step: int = 0  # levels.UP or DOWN: the value slot holds an amount to change the device's level by


@dataclass(frozen=True, slots=True)
class Later:
    """A command that runs when its delay is over (0: now), and what ends it `lasts` seconds later, if anything does."""

    command: Command
    delay: int
    ending: Command | None = None
    lasts: int = 0


@dataclass(frozen=True, slots=True)
class Reading:
    """What code reads: the current state of one device."""

    target: Candidate


@dataclass(frozen=True, slots=True)
class Chat:
    """Thanks, a greeting, a goodbye: nothing to do."""


@dataclass(frozen=True, slots=True)
class ListRequest:
    """A change to or a question about a list: which list and which entry, the decider answers next (lists.py)."""

    action: str


@dataclass(frozen=True, slots=True)
class ForecastRequest:
    """A question about the weather of coming days (forecast.py)."""


@dataclass(frozen=True, slots=True)
class CalendarRequest:
    """A question about the calendar (calendar.py)."""


@dataclass(frozen=True, slots=True)
class TimerRequest:
    """A timer to start (timer.py): it rings when its seconds are over."""

    seconds: int


@dataclass(frozen=True, slots=True)
class PastRequest:
    """A sensor's value over an earlier day (past.py); the day comes from the text."""

    target: Candidate
    statistic: str


@dataclass(frozen=True, slots=True)
class ChangeRequest:
    """When a device last made a change (changes.py), from its recorded state history."""

    target: Candidate
    change: str


@dataclass(frozen=True, slots=True)
class Missing:
    """What the home lacks for the request: no such room, or no device there that could do it.

    Said, not handed off: the text model, asked the same, may give a value from another room.
    """

    fact: str


@dataclass(frozen=True, slots=True)
class Playing:
    """What a player should find and play."""

    target: Candidate
    media: Media


Result = (
    Command | Reading | Playing | Missing | Chat | ListRequest | ForecastRequest | CalendarRequest | TimerRequest
    | PastRequest | ChangeRequest | Later
)

# Requests for more or less of something: "not so loud" is one.
_LEVEL_ACTIONS = frozenset({"set_brightness", "set_temperature", "set_volume", "volume_up", "volume_down"})
# What ends a while: the action that undoes the one it began with.
_ENDS = {"turn_on": "turn_off", "turn_off": "turn_on", "pause": "resume", "mute": "unmute"}


def command(
    form: Form,
    devices: dict[str, Candidate],
    text: str,
    here: str | None = None,
    previous: str | None = None,
    previous_device: str | None = None,
) -> Result:
    """What code does for the form, or HandOff when a rule says the decision path must not act.

    `here`: the area of the voice satellite the request came from; `previous`: the exchange before (previous_turn), and
    `previous_device`: the entity id of the one device it was about.
    """
    if _is_no_order(form.action, text):
        # Before any other reason: the text model reads it, and one that names the decider's wrong action misleads it.
        raise HandOff("the request may be no order: it may ask, report, forbid or set a condition")
    # A "no" or "wait" beside a stop confirms it, and a goodbye asks for nothing.
    if form.taken_back and form.action not in (*_STOPS, CHAT):
        raise HandOff("the user may take back what the request asks for")
    if form.action == READ and gives_a_level(text) and not only_asks(text) and not text.rstrip().endswith("?"):
        raise HandOff("the request gives a value: it may set it")
    result = _checked(form, devices, text, here, previous)
    if isinstance(result, Command):
        # A decider may take the opposite of a short request with high confidence.
        if says_the_opposite(text, result.action) and not form.action_from_rule:
            raise HandOff(f"the decider says {result.action}, the words say the opposite")
        result = _with_details(result, text)
        if result.action in SOUND_ACTIONS and not form.action_from_rule and \
                (said := sound_said(text)) != result.action:
            raise HandOff(f"the decider says {result.action}, the words say {said or 'neither'}")
        _check_target_is_named(result, form, text, previous, previous_device)
    if isinstance(result, Reading | PastRequest | ChangeRequest) and _WHY.search(text):
        raise HandOff("the question asks why: a device's state or its past does not answer it")
    return result


def _is_no_order(action: str, text: str) -> bool:
    """Whether the decider's action would change something the text does not order."""
    if action == PLAY:
        return only_asks(text) or forbids_playing(text)
    return action in ACTIONS and not orders(without_degree(text) if action in _LEVEL_ACTIONS else text)


def _check_target_is_named(
    command: Command, form: Form, text: str, previous: str | None, previous_device: str | None
) -> None:
    """HandOff when the request does not say clearly enough which switch, door or lock it is for."""
    target = command.target
    # HA does not say what a switch switches. A request may describe it, so only one that names nothing hands off.
    if isinstance(target, Candidate) and target.domain == "switch" and names_nothing(text):
        raise HandOff(f"{target.entity_id}: a switch the request does not name")
    if command.action == "stop":  # it only ends a move
        return
    if may_be_a_door(target) and target.entity_id != previous_device:
        check_door_is_named(target, form, text, previous)
    if not form.action_from_rule and opens_to_others(target):
        check_every_word_is_known(target, text, room_said=form.room_said)


def _with_details(command: Command, text: str) -> Command:
    """A switch-on with the colour or the speed the text asks for; HandOff for any other detail on and off would drop."""
    if command.action not in ("turn_on", "turn_off"):
        return command
    target = command.target
    device = target if isinstance(target, Candidate) else None
    names = (device.name, *device.aliases) if device else ()
    if not wants_more_than_a_switch(text, names):
        return command
    if device is not None and command.action == "turn_on":
        speed = None if says_a_comparative(text) else parse_brightness(spelled_out(text))
        colour = colour_said(without(text, names))
        if speed and SPEED in device.abilities:
            return Command("set_speed", "HassFanSetSpeed", device, {**target_slots(device), "percentage": speed})
        if speed is None and colour and COLOUR in device.abilities and only_a_colour(text, names):
            return Command("set_colour", "HassLightSet", device, {**target_slots(device), "color": colour})
    raise HandOff("the request asks for more than on or off")


def at_its_time(result: Result, timed: Timed) -> Later:
    """The order's command (`command` of its text) at the time the user gave; HandOff for one code cannot plan."""
    if not isinstance(result, Command) or result.step:  # an amount counts from the level the device has then
        raise HandOff("a command for later or for a while")
    if not timed.lasts:
        return Later(result, timed.delay)
    end = _ENDS.get(result.action)
    if end is None or (end == "turn_on" and isinstance(result.target, RoomGroup)):
        # Which of the room's lights were on is gone by then.
        raise HandOff("a command for a while: what is to follow it")
    if timed.ending and direction_said(timed.ending, end) != end:
        raise HandOff("a command for a while: it ends with something else than its opposite")
    ending = Command(end, _intent(end, result.target), result.target, _slots(ACTIONS[end], result.target, None))
    return Later(result, timed.delay, ending, timed.lasts)


def asks_only_for_now(text: str, language: str | None) -> bool:
    """Whether no word of the question asks for the past, a time or a reason, which no current state tells."""
    return not (looks_back(text, language) or _WHEN.search(text) or _WHY.search(text))


def _checked(
    form: Form, devices: dict[str, Candidate], text: str, here: str | None, previous: str | None
) -> Result:
    if (request := _request_without_device(form, text)) is not None:
        return request
    if form.room == OTHER_ROOM:
        return Missing("the room the user names is not in this home")
    if form.action == PAST:
        return _past_request(form, devices, text, here)
    if form.action == CHANGED:
        return _change_request(form, devices, text, here)
    if form.action == PLAY:
        return _play_request(form, devices, text, here)
    if form.action == READ and (reading := _quantity_read(form, devices, text, here, previous)) is not None:
        return reading
    if form.follows:  # the previous turn's device, wherever the user and the others of its kind are
        followed = devices[form.device]
        if followed.domain not in ACTIONS[form.action].domains:  # no other device of its room in its place
            raise HandOff(f"follow-up: {form.action} is not possible on the previous turn's {followed.entity_id}")
        return _device_command(form, followed, devices, text)
    _named_device_can(form, devices, text)
    if (room_lights := _room_lights(form, devices, text, here)) is not None:
        return room_lights
    _one_light_named(form, devices, text)
    if form.device == NO_DEVICE:
        if form.action == READ:
            raise HandOff("read: no device")
        return _missing_capable(form, devices, text)
    picked = _at_satellite(devices[form.device], devices, text, here, form.room)
    if isinstance(picked, Missing):
        return picked
    _placed(picked, devices, text, form.room, here)
    if form.action == READ:
        return _device_read(form, picked, devices, text, previous)
    return _device_command(form, picked, devices, text)


def _named_device_can(form: Form, devices: dict[str, Candidate], text: str) -> None:
    """HandOff when the request names the picked device and it cannot do the action: no other device takes its place."""
    if form.device == NO_DEVICE or form.action not in ACTIONS or form.action in SOUND_ACTIONS:
        return
    picked = devices[form.device]
    named = shares_a_word(picked, text) or (picked.domain == "cover" and (SHADES.search(text) or DOORS.search(text)))
    if named and picked.domain not in ACTIONS[form.action].domains:
        raise HandOff("the named device cannot do what the request seems to ask")


def _request_without_device(form: Form, text: str) -> Result | None:
    """The request when it names no device: chat, a list, the forecast, the calendar, a timer.

    HandOff for those the decision path leaves to the text model; None for a request about a device.
    """
    if form.several_requests:
        raise HandOff("several requests")
    if form.action == CHAT:
        if says_a_direction(text):  # a decider takes a bare "Rollo zu" for chat
            raise HandOff("the message may ask to switch or move something")
        return Chat()
    if form.action == REMEMBER:
        raise HandOff(REMEMBER_HANDOFF)
    if form.action in LIST_ACTIONS:
        if LIST_ACTIONS[form.action].intent is not None and (forbids(text) or only_asks(text)):
            raise HandOff("the request may be no order to change a list")
        return ListRequest(form.action)
    if form.action == FORECAST:
        return ForecastRequest()
    if form.action == CALENDAR:
        return CalendarRequest()
    if form.action == TIMER:
        return TimerRequest(timer_seconds(text))
    if form.action == NO_ACTION:
        raise HandOff("form: no action")
    return None


def _play_request(form: Form, devices: dict[str, Candidate], text: str, here: str | None) -> Playing | Missing:
    if form.media is None:
        raise HandOff("play: the form names no media")
    player = _player(form, devices, text, here)
    return player if isinstance(player, Missing) else Playing(player, form.media)


def _quantity_read(
    form: Form, devices: dict[str, Candidate], text: str, here: str | None, previous: str | None
) -> Reading | Missing | None:
    """A read of a quantity in the named room, a follow-up's room or the satellite's area; None for one device's."""
    if form.room != NO_ROOM and (quantity := quantity_in(text) or _followed(form, devices, text, previous)):
        return _read_in_room(form, quantity, devices, text)
    if here is not None and (quantity := _here_asked(form, devices, text, here)) and _tells(here, quantity, devices):
        return _read_in_room(replace(form, room=here), quantity, devices, text)
    return _unmeasured_in_home(devices, text)


def _tells(room: str, quantity: str, devices: dict[str, Candidate]) -> bool:
    """Whether the room's devices tell the quantity or that it is missing: the air's may come from the whole home's."""
    return quantity != AIR_QUALITY or any(d.area == room and measures(d, quantity) for d in devices.values())


def _room_lights(
    form: Form, devices: dict[str, Candidate], text: str, here: str | None
) -> Command | Missing | None:
    """Every light of the room, when the form or the text means them all; None otherwise."""
    if form.room_wide and not (form.device in devices and named_only_by(devices[form.device], devices, text)):
        if any(names(d, text) for d in devices.values() if d.domain == "light" and d.area == form.room):
            raise HandOff(f"all lights in {form.room}, but the text names some")
        if names_a_light_kind(text, devices):
            raise HandOff(f"all lights in {form.room}, but the text names a kind of light")
        return _room_command(form)
    if _means_the_rooms_lights(form, devices, text, here):
        return _room_command(form)
    return _light_here(form, devices, text, here) if here is not None else None


def _device_read(
    form: Form, picked: Candidate, devices: dict[str, Candidate], text: str, previous: str | None
) -> Reading:
    target = _in_room(_readable_target(picked, text), form.room, devices, text)
    if previous and form.room == NO_ROOM and target.area and _FOLLOW_UP.search(text):
        raise HandOff("a follow-up's room is the previous turn's")
    _lock_read_from_lock(target, text)
    lights = [d for d in devices.values() if d.domain == "light" and d.area == target.area]
    if target.domain == "light" and len(lights) > 1 and LIGHT_WORDS.search(text) and \
            not (names(target, text) or named_best_by(target, lights, text)):
        raise HandOff(f"several lights in {target.area}, the question names none")
    return Reading(target)


def _device_command(form: Form, picked: Candidate, devices: dict[str, Candidate], text: str) -> Command | Missing:
    if STOP_WORDS.search(text) and form.action not in _STOPS:
        raise HandOff(f"the user asks to stop, the form says {form.action}")
    action = ACTIONS[form.action]
    try:
        capable = _capable_target(form.action, picked, devices)
    except HandOff:
        if form.room == NO_ROOM:
            raise
        return _missing_capable(form, devices, text)  # the decider picked a device, the room has none that can do it
    target = _light_if_asked(_in_room(capable, form.room, devices, text), text)
    if not form.action_from_rule:
        _lock_as_said(form.action, target, text)
    return Command(form.action, _intent(form.action, target), target, _slots(action, target, form.value), form.step)


def parts_overlap(results: list[object]) -> bool:
    """Whether two parts of one message act on the same device, or on a room's lights and one of its lights."""
    targets = [target for result in results if (target := getattr(result, "target", None)) is not None]
    entities = [t.entity_id for t in targets if isinstance(t, Candidate)]
    groups = [t for t in targets if isinstance(t, RoomGroup)]
    if len(entities) != len(set(entities)) or len(groups) != len(set(groups)):
        return True
    return any(t.domain == g.domain and t.area == g.area for g in groups for t in targets if isinstance(t, Candidate))


def _past_request(
    form: Form, devices: dict[str, Candidate], text: str, here: str | None
) -> PastRequest | Missing:
    """The sensor whose earlier value is asked, in the named room (else the satellite's)."""
    # Checked first: handed off, the text model gives another room's values as this room's.
    if unmeasured := _unmeasured(form, devices, text, here):
        return unmeasured
    statistic = _statistic_asked(form, text)
    if form.device == NO_DEVICE:
        raise HandOff("past: no device")
    picked = _at_satellite(devices[form.device], devices, text, here, form.room)
    if isinstance(picked, Missing):
        return picked
    _placed(picked, devices, text, form.room, here)
    target = _in_room(picked, form.room, devices, text)
    if target.domain not in SENSOR_DOMAINS:
        raise HandOff(f"{target.entity_id} has no statistics")
    if _MANY.search(text):
        raise HandOff("past: the question names many devices")
    for quantity in quantities_in(text):
        if not measures(target, quantity):
            raise HandOff(f"{target.entity_id} does not measure {quantity}")
    return PastRequest(target, statistic)


def _statistic_asked(form: Form, text: str) -> str:
    """The earlier value the decider names, else past.DAY when the question asks how a quantity was; else HandOff."""
    if form.statistic not in (None, NO_STATISTIC):
        return form.statistic
    if quantity_in(text) and not _WHEN.search(text):
        return DAY
    raise HandOff("past: no value asked that statistics hold")


def _lock_as_said(action: str, target: Candidate, text: str) -> None:
    """HandOff unless an action on a lock is the one the text's lock words say (locks.py)."""
    # A decider may lock the door for an unlock command; a lock shuts some people out, so the words decide.
    if target.domain != "lock":
        return
    said = lock_action(text)
    if said != action:
        raise HandOff(f"{target.entity_id}: the decider says {action}, the words say {said or 'neither'}")


def _lock_read_from_lock(target: Candidate, text: str) -> None:
    """Hand off a question in lock words that a device other than a lock would answer."""
    # Handed off, not declined: a home may hold its lock as another kind of entity, which the text model can find.
    if target.domain != "lock" and lock_direction(text) is not None:
        raise HandOff(f"{target.entity_id} is no lock, the question asks whether one is locked")


def _change_request(
    form: Form, devices: dict[str, Candidate], text: str, here: str | None
) -> ChangeRequest | Missing:
    """The device whose last change is asked: the decider's pick, in the named room (else the satellite's)."""
    if form.change is None or form.device == NO_DEVICE:
        raise HandOff("changed: no device")
    picked = _at_satellite(devices[form.device], devices, text, here, form.room)
    if isinstance(picked, Missing):
        return picked
    _placed(picked, devices, text, form.room, here)
    target = _in_room(picked, form.room, devices, text)
    if not can_make(form.change, target):
        raise HandOff(f"{target.entity_id} cannot be {form.change}")
    return ChangeRequest(target, form.change)


def _room_command(form: Form) -> Command:
    """Every light in the form's room: HA's intent with area and domain."""
    if form.action not in ROOM_ACTIONS or form.room in (NO_ROOM, OTHER_ROOM):
        raise HandOff(f"{form.action} on a whole room")
    if form.step:
        raise HandOff(f"{form.action} by an amount on a whole room: each light has its own level")
    group = RoomGroup("light", form.room)
    action = ACTIONS[form.action]
    return Command(form.action, action.intent, group, _slots(action, group, form.value))


def _means_the_rooms_lights(form: Form, devices: dict[str, Candidate], text: str, here: str | None) -> bool:
    """Whether a light request means every light of the room it names, or of the satellite's own room."""
    stated = form.room_named and form.room_clear
    own = here is not None and form.room == here and (form.room_clear or not form.room_named)
    return (form.action in ROOM_ACTIONS and form.room not in (NO_ROOM, OTHER_ROOM) and (stated or own)
            and lights_in(devices, form.room) > 1 and says_only_light(text, devices))


def _light_here(form: Form, devices: dict[str, Candidate], text: str, here: str) -> Command | Missing | None:
    """The lights around the user, for a request for the light that names no room, as in HA's own sentences."""
    if form.action not in ROOM_ACTIONS or form.room != NO_ROOM or form.room_named:
        return None
    if not (asks_for_the_light(text) and says_only_light(text, devices)):
        return None
    lights = [d for d in devices.values() if d.domain == "light" and d.area == here]
    if len(lights) == 1:  # by its name: a follow-up needs the one device
        return _device_command(form, lights[0], devices, text)
    return _room_command(replace(form, room=here)) if lights else None


def _one_light_named(form: Form, devices: dict[str, Candidate], text: str) -> None:
    """Hand off when one of several lights in the named room would be switched without the text naming it."""
    picked = devices.get(form.device)
    if (form.action in ROOM_ACTIONS and picked is not None and picked.domain == "light"
            and form.room not in (NO_ROOM, OTHER_ROOM) and lights_in(devices, form.room) > 1
            and not named_only_by(picked, devices, text) and not named_without_room(picked, devices, text)):
        raise HandOff(f"one of the lights in {form.room}, none named")


def _followed(form: Form, devices: dict[str, Candidate], text: str, previous: str | None) -> str | None:
    """The quantity of the previous exchange, for a follow-up that names only a room; None for none or several.

    HandOff when the follow-up names something else and the decider still picks the previous quantity's device.
    """
    if previous is None or not _FOLLOW_UP.search(text) or (quantity := quantity_in(previous)) is None:
        return None
    if not form.topic_said:
        return quantity
    picked = devices.get(form.device)
    if form.room_said:  # the other words may only ask about the room: the pick tells whether they name a device
        return None if picked is not None and not measures(picked, quantity) else quantity
    if picked is not None and measures(picked, quantity) and not shares_a_word(picked, text):
        raise HandOff(f"the follow-up names something, {picked.entity_id} answers the turn before")
    return None


def _here_asked(form: Form, devices: dict[str, Candidate], text: str, here: str | None) -> str | None:
    """The quantity a satellite request asks about where it is."""
    picked = devices.get(form.device)
    if here is None or form.room != NO_ROOM or _OUTDOOR.search(text) or _FOLLOW_UP.search(text):
        return None
    if picked is not None and named_only_by(picked, devices, text):
        return None
    return quantity_in(text)


def _unmeasured(form: Form, devices: dict[str, Candidate], text: str, here: str | None) -> Missing | None:
    """Missing when the named room, else the satellite's, has no device measuring the quantity asked of it."""
    place: str | None
    if form.room != NO_ROOM and (quantity := quantity_in(text)):
        place = form.room
    elif quantity := _here_asked(form, devices, text, here):
        place = here
    else:
        return None
    if quantity == AIR_QUALITY or any(d.area == place and measures(d, quantity) for d in devices.values()):
        return None  # what else may tell about the air is the text model's to find
    return Missing(f"there is no device in {place} that measures {quantity}")


def _unmeasured_in_home(devices: dict[str, Candidate], text: str) -> Missing | None:
    """Missing when the read names a quantity of HOME_QUANTITIES that no device of the home measures."""
    for quantity, words in HOME_QUANTITIES.items():
        if words.search(text) and not any(measures(d, quantity) for d in devices.values()):
            return Missing(f"there is no device in this home that measures {quantity}")
    return None


def _read_in_room(form: Form, quantity: str, devices: dict[str, Candidate], text: str) -> Reading | Missing:
    """A quantity in a named room, read from the decider's pick among the devices measuring it, else the only one.

    Missing when there is none; HandOff for several and no pick among them.
    """
    _one_device_now(text)
    fitting = [d for d in devices.values() if d.area == form.room and measures(d, quantity)]
    if not fitting and quantity == AIR_QUALITY:  # other devices may tell about it
        raise HandOff(f"no device in {form.room} measures {quantity}")
    if not fitting:
        return Missing(f"there is no device in {form.room} that measures {quantity}")
    picked = devices.get(form.device)
    if picked not in fitting and len(fitting) > 1:
        raise HandOff(f"{len(fitting)} devices in {form.room} measure {quantity}")
    target = picked if picked in fitting else fitting[0]
    if named_better_than(target, fitting, text):
        raise HandOff(f"{target.entity_id}: the text names another device that measures {quantity}")
    return Reading(_readable_target(target, text))


def _missing_capable(form: Form, devices: dict[str, Candidate], text: str) -> Missing:
    """Missing when the named room has no device that could do the action; HandOff otherwise."""
    action = ACTIONS[form.action]
    if form.room == NO_ROOM or any(d.area == form.room and d.domain in action.domains for d in devices.values()):
        raise HandOff(f"form {form.action}: no device")
    # A device without a room may be anywhere: a request naming it with a room lacks no device.
    if any(d.area is None and d.domain in action.domains and names(d, text) for d in devices.values()):
        raise HandOff(f"form {form.action}: the text names a device without a room")
    return Missing(f"there is no device in {form.room} that can {action.description}")


def _player(form: Form, devices: dict[str, Candidate], text: str, here: str | None) -> Candidate | Missing:
    """The player to play on: the one named, else the only player in the named room or else the satellite's area.

    HandOff for several or none there; Missing when the decider's pick is in another room than the satellite's.
    """
    if form.device != NO_DEVICE:
        picked = devices[form.device]
        unplaced = form.room == NO_ROOM and here is None and not named_only_by(picked, devices, text)
        if unplaced and sum(d.domain in MEDIA_DOMAINS for d in devices.values()) > 1:
            # A typed play request with several players: the decider's pick is a guess.
            raise HandOff("several players, the request places none")
        local = _at_satellite(picked, devices, text, here, form.room)
        if isinstance(local, Missing):
            return local
        target = _in_room(local, form.room, devices, text)
        if target.domain not in MEDIA_DOMAINS:
            raise HandOff(f"{target.entity_id} cannot play")
        return target
    area = here if form.room == NO_ROOM else form.room
    players = [d for d in devices.values() if d.domain in MEDIA_DOMAINS and area is not None and d.area == area]
    if len(players) != 1:
        raise HandOff(f"{len(players)} players in {area}")
    return players[0]


def _at_satellite(
    picked: Candidate, devices: dict[str, Candidate], text: str, here: str | None, room: str
) -> Candidate | Missing:
    """The device of the picked kind in the satellite's area, for a request naming neither a room nor the device.

    HandOff for several there; Missing for none there and the pick in another room.
    """
    if here is None or room != NO_ROOM or picked.area == here or named_only_by(picked, devices, text):
        return picked
    kind = (picked.domain, picked.measures)
    local = [d for d in devices.values() if (d.domain, d.measures) == kind and d.area == here]
    if len(local) > 1:
        raise HandOff(f"several {picked.domain} devices in {here}, the satellite's area")
    if local:
        return local[0]
    if picked.area is None:  # it may be anywhere
        return picked
    return Missing(f"there is no device like {picked.name} in {here}, where the user is; {picked.name} is in "
                   f"{picked.area}")


def _light_if_asked(target: Candidate, text: str) -> Candidate:
    """A request for a light acts on a light, or on a switch named as one."""
    # Else a decider may switch on another switch named after the room a compound light word names.
    if LIGHT_WORDS.search(text) and not is_a_light(target):
        raise HandOff(f"the user asks for a light, {target.entity_id} is none")
    return target


def _in_room(target: Candidate, room: str, devices: dict[str, Candidate], text: str) -> Candidate:
    """The target, when the room the request names allows it; HandOff otherwise."""
    if room in (NO_ROOM, target.area):
        return target
    # An area is not mandatory in HA, and a room word cannot place such a device.
    if target.area is None and named_only_by(target, devices, text):
        return target
    raise HandOff(f"{target.entity_id} is not in {room}")


def _readable_target(picked: Candidate, text: str) -> Candidate:
    """The picked device, when it can answer the question; HandOff otherwise."""
    if picked.domain not in READABLE:
        raise HandOff(f"{picked.entity_id} cannot be read")
    _one_device_now(text)
    outdoor_named = any(_OUTDOOR.search(name) for name in (picked.name, *picked.aliases, picked.area or ""))
    if _OUTDOOR.search(text) and picked.domain != "weather" and not outdoor_named:
        raise HandOff(f"the question is about outdoors, {picked.entity_id} is not")
    for quantity in quantities_in(text):
        if not measures(picked, quantity):
            raise HandOff(f"{picked.entity_id} does not measure {quantity}")
    kind = (picked.measures or "").split(" ")[0]
    if (kind == "power" and _SO_FAR.search(text)) or (kind == "energy" and _NOW.search(text)):
        raise HandOff(f"{picked.entity_id} measures {kind}, the question asks for the other")
    return picked


def _one_device_now(text: str) -> None:
    """HandOff unless the question asks for one device's current state."""
    if _MANY.search(text):
        raise HandOff("a read answers for one device, the question names many")
    if _PAST.search(text):
        raise HandOff("a read gives the current state, the question asks about the past")


def _capable_target(action_name: str, picked: Candidate, devices: dict[str, Candidate]) -> Candidate:
    """The picked device, or the one device in its room that can do the action; HandOff otherwise."""
    # A mute for the satellite's microphone-mute switch means the room's media player.
    domains = ACTIONS[action_name].domains
    if picked.domain in domains:
        return picked
    capable = [d for d in devices.values() if d.domain in domains and picked.area and d.area == picked.area]
    if len(capable) != 1:
        raise HandOff(f"{action_name} is not possible on {picked.entity_id}")
    return capable[0]


def _intent(action_name: str, target: Target) -> str:
    # HA stops covers and valves only: stopping a media player is a pause.
    if action_name == "stop" and target.domain == "media_player":
        return "HassMediaPause"
    return ACTIONS[action_name].intent


def _slots(action: Action, target: Target, value: int | None) -> dict[str, Any]:
    slots: dict[str, Any] = {**target_slots(target), **action.fixed_slots}
    if action.value_slot:
        if value is None:
            raise HandOff(f"{action.intent} without a value")
        slots[action.value_slot] = value
    return slots


def _placed(picked: Candidate, devices: dict[str, Candidate], text: str, room: str, here: str | None) -> None:
    """Hand off when nothing places the decider's pick among the devices of its kind, or the text names one better."""
    # Also with a room: one taken from the previous answer must not turn a follow-up into a read of another device.
    kind = [d for d in devices.values() if (d.domain, d.measures) == (picked.domain, picked.measures)]
    if named_better_than(picked, kind, text):
        raise HandOff(f"{picked.entity_id}: the text names another device of its kind better")
    if room != NO_ROOM or (here is not None and picked.area == here) or only_of_its_kind(picked, devices):
        return
    if named_only_by(picked, devices, text) or named_best_by(picked, kind, text):
        return
    if picked.playing and sum(d.playing for d in kind) == 1:
        return
    raise HandOff(f"{picked.entity_id}: neither a room nor its name sets it apart from the others of its kind")
