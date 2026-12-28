"""Whether a household rule about a room leaves a device elsewhere alone. No HA imports."""

from ..languages import LANGUAGES, pattern
from .covers import DOORS, SHADES, is_a_shade
from .decision import Candidate, RoomGroup, Target
from .follow_up import FOLLOWED, names_nothing
from .household import Rule
from .rooms import is_a_room, kinds_of_room, names_another_room

# Words for a floor, the house or outdoors: no area tells which devices are there.
_WIDE_PLACES = pattern(lambda language: f"{language.rooms.several}|{language.reads.outdoors}")
# Words that make a rule naming a room one about the others.
_ELSEWHERE = pattern(lambda language: language.rooms.elsewhere)


def spares(rule: Rule, target: Target | None, text: str, devices: list[Candidate], areas: dict[str, list[str]]) -> bool:
    """Whether a rule that only hands off is about rooms the target is clearly not in; any doubt is no.

    Only a room can be told apart: a rule about a thing may mean any device, under a name the rule does not use.
    `areas`: the aliases by area.
    """
    if not rule.triggers or target is None or names_nothing(text) or _ELSEWHERE.search(rule.text):
        return False
    if any(_WIDE_PLACES.search(trigger) or not is_a_room(trigger, areas) for trigger in rule.triggers):
        return False
    if isinstance(target, RoomGroup):
        targets = [d for d in devices if (d.domain, d.area) == (target.domain, target.area)]
    else:
        targets = [target]
    return bool(targets) and all(_is_elsewhere(d, rule, areas) for d in targets)


def _is_elsewhere(device: Candidate, rule: Rule, areas: dict[str, list[str]]) -> bool:
    if device.area is None or not _tells_what_it_is(device):
        return False
    area_names = (device.area, *areas.get(device.area, ()))
    if any(_WIDE_PLACES.search(name) for name in area_names):
        return False
    ruled = " / ".join((rule.text, *rule.triggers))
    names = (*area_names, device.name, *device.aliases)
    if kinds_of_room([ruled]) & kinds_of_room(names) or any(name.casefold() in ruled.casefold() for name in names):
        return False
    if any(trigger.casefold() in name.casefold() for trigger in rule.triggers for name in names):
        return False
    return all(any(names_another_room(trigger, device.area, areas, code) for code in LANGUAGES)
               for trigger in rule.triggers)


def _tells_what_it_is(device: Candidate) -> bool:
    """Whether the device cannot be a door or a machine of another room: a switch, a lock or a cover may be one."""
    if device.domain != "cover":
        return device.domain in FOLLOWED
    named = " ".join((device.name, *device.aliases))
    return SHADES.search(named) is not None or (is_a_shade(device) and not DOORS.search(named))
