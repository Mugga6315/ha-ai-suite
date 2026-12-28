"""Whether a request names the door or the lock it would move: a wrong move locks people out or opens a way in."""

import re

from ..languages import pattern
from .covers import DOORS, SHADES, may_be_a_door
from .decision import STOPWORDS, Candidate, Target
from .follow_up import naming_words
from .form import Form
from .naming import names, says, shares_a_word
from .orders import without_asking
from .turn import HandOff, describe

# The words an order for a door or a lock is made of, besides names: the door, the verb, the room.
_DOOR_ORDER = pattern(lambda language: (
    rf"\w*(?:{language.covers.doors}|{language.covers.shades}|{language.locks.unlocked}|{language.locks.locked}|"
    rf"{language.rooms.words})\w*|\b(?:{language.orders.imperative})\b"
))
_IN_A_ROOM = pattern(lambda language: rf"\b(?:{language.rooms.before_room})\s+\w+")
_ANY_DOOR = pattern(lambda language: language.covers.any_door)


def opens_to_others(target: Target) -> bool:
    """Whether a wrong move of the target locks or opens a way in."""
    return target.domain == "lock" or may_be_a_door(target)


def check_door_is_named(door: Candidate, form: Form, text: str, previous: str | None) -> None:
    """HandOff when neither the request nor the turn before names this cover."""
    if not _names_door(door, form, text) and not (previous and _named_before(door, previous)):
        raise HandOff(f"{door.entity_id}: a cover that may be a door, the request does not name it")


def check_every_word_is_known(target: Target, text: str, *, room_said: bool) -> None:
    """HandOff when a word of the request is none of those an order for this door is made of.

    It may turn the order round or set a condition, and no list holds all words that do; the text model reads it.
    """
    called = " ".join((target.name, *target.aliases, target.area or "")) if isinstance(target, Candidate) else target.area
    known = STOPWORDS | set(re.findall(r"[^\W\d]+", called.casefold()))
    said = _DOOR_ORDER.sub(" ", without_asking(text))
    if room_said:  # by an alias of the room, which a device does not tell
        said = _IN_A_ROOM.sub(" ", said)
    if not set(naming_words(said).split()) <= known:
        raise HandOff(f"{describe(target)}: a door or a lock, and the request has a word code does not know")


def _names_door(door: Candidate, form: Form, text: str) -> bool:
    """Whether the request says a word of the cover's name, its room, or a word for its kind."""
    if DOORS.search(text):
        return True
    # A word for a shade names no cover that is called a door.
    if door.measures is None and SHADES.search(text) and not DOORS.search(" ".join((door.name, *door.aliases))):
        return True
    said_room = form.room_said and form.room == door.area
    return said_room or _says_area(door, text) or shares_a_word(door, naming_words(text))


def _named_before(door: Candidate, previous: str) -> bool:
    """Whether the turn before named this cover: any other door shares the words for a door."""
    return names(door, previous) or _says_area(door, previous) or \
        shares_a_word(door, naming_words(_ANY_DOOR.sub(" ", previous)))


def _says_area(door: Candidate, text: str) -> bool:
    return door.area is not None and says(door.area, text)
