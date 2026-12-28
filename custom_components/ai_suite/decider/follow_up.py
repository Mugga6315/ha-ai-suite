"""A request that only continues the one before: it names no device, room, thing or time. No HA imports."""

import re

from ..languages import LANGUAGES, alternatives
from .decision import spelled_out

# Kinds whose device says what it does. A lock, cover or switch may hold a door, and HA does not say what a switch
# switches, so a bare word never reaches them.
FOLLOWED = frozenset({"climate", "fan", "light", "media_player", "remote"})
# How long a turn's device stays the one a bare request means.
FOLLOW_UP_SECONDS = 300
_LIGHT = re.compile(rf"\b{alternatives(lambda language: language.lights.of_the_room)}\b", re.IGNORECASE)
_WORDS = re.compile(r"[^\W\d]+")
# A join word after the first word starts a second request, which a follow-up's one action would drop.
_JOIN = re.compile(alternatives(lambda language: language.timers.joins), re.IGNORECASE)
_FOLLOW_UPS = [language.requests.follow_up for language in LANGUAGES.values()]
_NAMELESS = [language.requests.follow_up | language.requests.bare for language in LANGUAGES.values()]
_FILLER = frozenset().union(*_NAMELESS, *(
    words for language in LANGUAGES.values()
    for words in (language.stopwords, language.function_words, language.calendar.filler)
))
_NUMBER = r"\d+(?:[.,]\d+)?"
_UNIT = (rf"(?:%|°|{alternatives(lambda language: language.reads.percent)}"
         rf"|{alternatives(lambda language: language.reads.degrees)})")
# A number that is a level or an amount: with its unit, or after the word for a level. Any other may be a time.
_LEVEL = re.compile(
    rf"{_NUMBER}\s*{_UNIT}|\b{alternatives(lambda language: language.levels.at)}\s+{_NUMBER}", re.IGNORECASE
)


def continues_previous(text: str) -> bool:
    """Whether every word of the request is one that continues the request before."""
    text = spelled_out(text).casefold()
    if _a_number_is_no_level(text):
        return False
    said = _WORDS.findall(text)
    if any(_JOIN.fullmatch(word) for word in said[1:]):
        return False
    return bool(said or _LEVEL.search(text)) and any(all(word in follow_up for word in said)
                                                    for follow_up in _FOLLOW_UPS)


def asks_for_the_light(text: str) -> bool:
    """Whether the request names light as such, and nothing else."""
    rest, said = _LIGHT.subn(" ", spelled_out(text))
    return said > 0 and names_nothing(rest) and not _a_number_is_no_level(rest)


def gives_a_level(text: str) -> bool:
    """Whether a number of the text is a level or an amount."""
    return _LEVEL.search(spelled_out(text)) is not None


def _a_number_is_no_level(text: str) -> bool:
    """Whether a number of the text, in digits, is neither a level nor an amount: it may be a time."""
    return re.search(r"\d", _LEVEL.sub(" ", text)) is not None


def naming_words(text: str) -> str:
    """The words of the request that may name something: none of those a request without a name is made of."""
    return " ".join(word for word in _WORDS.findall(text.casefold()) if not any(word in bare for bare in _NAMELESS))


def names_a_topic(text: str) -> bool:
    """Whether a word of the question may say what it asks about: one that is no filler."""
    return any(word not in _FILLER for word in _WORDS.findall(text.casefold()))


def names_nothing(text: str) -> bool:
    """Whether no word of the request names a device, a room or a thing."""
    said = _WORDS.findall(spelled_out(text).casefold())
    return any(all(word in nameless for word in said) for nameless in _NAMELESS)
