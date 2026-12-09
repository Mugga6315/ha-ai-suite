"""A request that only continues the one before: it names no device, room, thing or time. No HA imports."""

import re

from ..languages import LANGUAGES, alternatives
from .decision import spelled_out

# Kinds whose device says what it does. A lock, cover or switch may hold a door, and HA does not say what a switch
# switches, so a bare word never reaches them.
FOLLOWED = frozenset({"climate", "fan", "light", "media_player", "remote"})
# How long a turn's device stays the one a bare request means.
FOLLOW_UP_SECONDS = 300
_WORDS = re.compile(r"[^\W\d]+")
# A join word after the first word starts a second request, which a follow-up's one action would drop.
_JOIN = re.compile(alternatives(lambda language: language.timers.joins), re.IGNORECASE)
_FOLLOW_UPS = [language.requests.follow_up for language in LANGUAGES.values()]
_NUMBER = r"\d+(?:[.,]\d+)?"
_UNIT = (rf"(?:%|°|{alternatives(lambda language: language.reads.percent)}"
         rf"|{alternatives(lambda language: language.reads.degrees)})")
# A number that is a level or an amount: with its unit, or after the word for a level. Any other may be a time.
_LEVEL = re.compile(
    rf"{_NUMBER}\s*{_UNIT}|\b{alternatives(lambda language: language.levels.at)}\s+{_NUMBER}", re.IGNORECASE
)


def continues_previous(text: str) -> bool:
    """Whether every word of the request is one that continues the request before (on, louder, to 20 percent)."""
    text = spelled_out(text).casefold()
    if re.search(r"\d", _LEVEL.sub(" ", text)):
        return False
    said = _WORDS.findall(text)
    if any(_JOIN.fullmatch(word) for word in said[1:]):
        return False
    return bool(said or _LEVEL.search(text)) and any(all(word in follow_up for word in said)
                                                    for follow_up in _FOLLOW_UPS)
