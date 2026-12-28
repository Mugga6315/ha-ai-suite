"""Whether a request's number is the level to set or an amount to change the level by. No HA imports."""

import re

from ..languages import alternatives, pattern
from .decision import spelled_out
from .turn import HandOff

UP, DOWN = 1, -1
_NUMBER = r"(?P<number>\d+(?:[.,]\d+)?)"
_PERCENT = alternatives(lambda language: language.reads.percent)
_UNIT = rf"(?:%|°|{_PERCENT}|{alternatives(lambda language: language.reads.degrees)})"
_HIGHER = alternatives(lambda language: language.levels.higher)
_LOWER = alternatives(lambda language: language.levels.lower)
# A comparative says the way of an amount; the other way words also stand beside a level (down to 20 percent).
_COMPARATIVES = {UP: re.compile(rf"\b{_HIGHER}\b", re.IGNORECASE), DOWN: re.compile(rf"\b{_LOWER}\b", re.IGNORECASE)}
_OTHER_WAYS = {UP: pattern(lambda language: rf"\b(?:{language.levels.up})\b"),
               DOWN: pattern(lambda language: rf"\b(?:{language.levels.down})\b")}
_MORE = alternatives(lambda language: language.levels.more)
_PARTLY = re.compile(rf"\b(?:{alternatives(lambda language: language.levels.partly)}|{_MORE})\b", re.IGNORECASE)
_OPEN_WAY = re.compile(rf"\b{_MORE}\b", re.IGNORECASE)
_HALF = pattern(lambda language: language.requests.half)
_AT = re.compile(rf"\b{alternatives(lambda language: language.levels.at)}\s+{_NUMBER}", re.IGNORECASE)
_BY = re.compile(rf"\b{alternatives(lambda language: language.levels.by)}\s+\d", re.IGNORECASE)
# The amount with its unit right before a comparative (20 percent brighter): in any other order, or without the
# unit (a device's number), the number may be the level or no amount at all.
_AMOUNT_THEN_COMPARATIVE = re.compile(
    rf"\d\s*{_UNIT}\s+(?:{_MORE}\s+)?(?:{_HIGHER}|{_LOWER})\b", re.IGNORECASE
)


def step_of(text: str) -> int:
    """UP or DOWN when the text's number is an amount to change a level by; 0 when it is the level or there is none.

    HandOff when the words leave open whether the number is the level or an amount, or which way the level goes.
    """
    text = spelled_out(text)
    comparatives = [way for way, words in _COMPARATIVES.items() if words.search(text)]
    if not re.search(r"\d", text):
        if comparatives and _HALF.search(text):  # half as bright: an amount no number gives
            raise HandOff("level: a half that may be the level or an amount to change it by")
        return 0
    if (level := level_stated(text)) and not _BY.search(text):
        return 0
    ways = {*comparatives, *(way for way, words in _OTHER_WAYS.items() if words.search(text))}
    if not (level or ways or _BY.search(text) or _OPEN_WAY.search(text)):
        return 0
    if not level and len(ways) == 1 and (_BY.search(text) or (comparatives and _AMOUNT_THEN_COMPARATIVE.search(text))):
        return ways.pop()
    raise HandOff("level: the number may be the level or an amount to change it by")


def says_a_comparative(text: str) -> bool:
    """Whether the text asks for more or less of something: brighter, warmer, quieter."""
    return any(words.search(text) for words in _COMPARATIVES.values())


def says_partly(text: str) -> bool:
    """Whether the text asks for a part of the way without a number: a bit, a little more."""
    return _PARTLY.search(text) is not None


def level_stated(text: str) -> bool:
    """Whether the text gives a level in so many words: to 20 percent."""
    return _AT.search(spelled_out(text)) is not None


def stated_level(text: str) -> float | None:
    """The level the text gives in so many words (to 20), whatever other numbers it holds; None without one."""
    found = _AT.search(spelled_out(text))
    return float(found["number"].replace(",", ".")) if found else None
