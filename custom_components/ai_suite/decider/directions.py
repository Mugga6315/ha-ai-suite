"""Whether a request's words say on or off, open or close, sound off or on."""

from collections.abc import Iterable
import re

from ..languages import LANGUAGES, pattern
from .levels import says_a_comparative

_SAID = {
    "turn_on": pattern(lambda language: language.directions.on),
    "turn_off": pattern(lambda language: language.directions.off),
    "open": pattern(lambda language: language.directions.open),
    "close": pattern(lambda language: language.directions.close),
}
_MUTE = pattern(lambda language: language.directions.mute)
_UNMUTE = pattern(lambda language: language.directions.unmute)
_MORE_THAN_A_SWITCH = pattern(lambda language: language.requests.more_than_a_switch)
COLOURS = {word: name for language in LANGUAGES.values() for word, name in language.requests.colours.items()}
SOUND_ACTIONS = frozenset({"mute", "unmute"})
_OPPOSITE = {"turn_on": "turn_off", "turn_off": "turn_on", "open": "close", "close": "open"}


def says_on_or_off(text: str) -> bool:
    """Whether the text switches something on or off."""
    return any(_SAID[action].search(text) for action in ("turn_on", "turn_off"))


def says_a_direction(text: str) -> bool:
    """Whether the text says on, off, open or close."""
    return any(said.search(text) for said in _SAID.values())


def says_the_opposite(text: str, action: str) -> bool:
    """Whether the text says the action's opposite, and nowhere the action itself."""
    if (opposite := _OPPOSITE.get(action)) is None:
        return False
    return _SAID[opposite].search(text) is not None and _SAID[action].search(text) is None


def sound_said(text: str) -> str | None:
    """The action on the sound the text says: "mute" or "unmute"; None for neither."""
    if _UNMUTE.search(text):
        return "unmute"
    return "mute" if _MUTE.search(text) else None


def direction_said(text: str, action: str) -> str | None:
    """Of the action and its opposite, the one the text says alone; None for neither, both, or an action without one."""
    if action in SOUND_ACTIONS:
        return sound_said(text)
    if (opposite := _OPPOSITE.get(action)) is None:
        return None
    said = [name for name in (action, opposite) if _SAID[name].search(text)]
    return said[0] if len(said) == 1 else None


def colour_said(text: str) -> str | None:
    """Home Assistant's name of the one colour the text says; None for none or several."""
    said = set(_colours(text))
    return said.pop() if len(said) == 1 else None


def wants_more_than_a_switch(text: str, names: Iterable[str]) -> bool:
    """Whether the text asks for what on and off cannot do, the device's names aside."""
    rest = without(text, names)
    return _colours(rest) != [] or _more_than_a_colour(rest)


def only_a_colour(text: str, names: Iterable[str]) -> bool:
    """Whether a colour is all the text asks for beyond on and off."""
    rest = without(text, names)
    return _colours(rest) != [] and not _more_than_a_colour(rest)


def _more_than_a_colour(text: str) -> bool:
    return _MORE_THAN_A_SWITCH.search(text) is not None or says_a_comparative(text)


def _colours(text: str) -> list[str]:
    """Home Assistant's names of the colours the text says."""
    return [COLOURS[word] for word in re.findall(r"\w+", text.lower()) if word in COLOURS]


def without(text: str, names: Iterable[str]) -> str:
    """The text without the device's names, which may hold any word."""
    for name in names:
        text = re.sub(re.escape(name), " ", text, flags=re.IGNORECASE)
    return text
