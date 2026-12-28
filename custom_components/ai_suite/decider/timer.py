"""Timers on the decision path: the route, and how long a request that only starts one runs."""

from itertools import pairwise
import re
from typing import NamedTuple

from ..languages import LANGUAGES, alternatives, pattern
from .decision import spelled_out
from .turn import HandOff

TIMER = "timer"
TIMER_DESCRIPTION = ("start a timer that rings when its time is over (a timer for 5 minutes, a timer for 2 hours, an "
                     "egg timer): only starting one")

_HALF = alternatives(lambda language: language.timers.half)
_ONE_AND_A_HALF = alternatives(lambda language: language.timers.one_and_a_half)
_SECONDS = alternatives(lambda language: language.timers.seconds)
# One part of a duration: a count and its unit. Digits are up to three with one decimal, not part of a longer
# number (a thousands separator would read as a decimal); a word for one counts no seconds (a second timer).
_PART = re.compile(
    rf"\b(?:(?P<digits>(?<![\d.,])\d{{1,3}}(?:[.,]\d)?(?![.,]?\d))[\s-]*"
    rf"|(?P<one_and_a_half>{_ONE_AND_A_HALF})\s+|(?P<half>{_HALF})\s+"
    rf"|(?P<one>{alternatives(lambda language: language.timers.one)})\s+(?!{_SECONDS}\b))"
    rf"(?:(?P<hours>{alternatives(lambda language: language.timers.hours)})"
    rf"|(?P<minutes>{alternatives(lambda language: language.timers.minutes)})"
    rf"|(?P<seconds>{_SECONDS}))\b",
    re.IGNORECASE,
)
_UNIT_SECONDS = {"hours": 3600, "minutes": 60, "seconds": 1}  # largest first, the order a duration names them in
_WORD_COUNTS = {"one_and_a_half": 1.5, "half": 0.5, "one": 1.0}
# What may stand between two parts of one duration (an hour and 30 minutes).
_JOINED = re.compile(rf"\s*(?:,|\b{alternatives(lambda language: language.timers.joins)}\b)?\s*", re.IGNORECASE)
_TIMER_WORD = pattern(lambda language: language.timers.word)
# All a request that only starts a timer says beside the duration, by language. Any other word may name the
# timer, count timers, give a second time or ask for something else, and a decider misses some of these.
_FILLERS = [language.timers.filler for language in LANGUAGES.values()]
_WORDS = re.compile(r"\w+")


class Duration(NamedTuple):
    """A duration of a text: where it stands and how long it is."""

    start: int
    end: int
    seconds: int


def names_a_timer(text: str) -> bool:
    """Whether a word of the text is one for a timer."""
    return any(_TIMER_WORD.fullmatch(word) for word in _WORDS.findall(text))


def has_duration(text: str) -> bool:
    """Whether a text whose numbers are digits (spelled_out) says how long something is."""
    return _PART.search(text) is not None


def only_duration(text: str) -> Duration:
    """The one duration of a text whose numbers are digits (spelled_out); HandOff for none or several."""
    parts = list(_PART.finditer(text))
    if not parts:
        raise HandOff("timer: no duration in the text")
    if not all(_one_duration(text, before, after) for before, after in pairwise(parts)):
        raise HandOff("timer: several durations in the text")
    seconds = round(sum(_count(part) * _UNIT_SECONDS[_unit(part)] for part in parts))
    if seconds < 1:
        raise HandOff("timer: no time to run")
    return Duration(parts[0].start(), parts[-1].end(), seconds)


def timer_seconds(text: str) -> int:
    """How long the timer the text asks for runs, in seconds.

    HandOff unless the text only starts one timer: a word for a timer, one duration, beside them only filler.
    """
    text = spelled_out(text)
    duration = only_duration(text)
    beside = _WORDS.findall(f"{text[:duration.start]} {text[duration.end:]}".lower())
    others = [word for word in beside if not _TIMER_WORD.fullmatch(word)]
    if len(others) == len(beside):
        raise HandOff("timer: no word for a timer in the text")
    # In the language that knows most of the words: one language's filler is another's name (the den).
    unknown = min(([word for word in others if word not in filler] for filler in _FILLERS), key=len)
    if unknown:
        raise HandOff(f"timer: {unknown[0]!r} may name it or ask for more")
    return duration.seconds


def _one_duration(text: str, before: re.Match[str], after: re.Match[str]) -> bool:
    """Whether two parts that follow each other are one duration: joined, the smaller unit second."""
    units = list(_UNIT_SECONDS)
    smaller_second = units.index(_unit(before)) < units.index(_unit(after))
    return smaller_second and _JOINED.fullmatch(text, before.end(), after.start()) is not None


def _count(part: re.Match[str]) -> float:
    if part["digits"]:
        return float(part["digits"].replace(",", "."))
    return next(count for word, count in _WORD_COUNTS.items() if part[word])


def _unit(part: re.Match[str]) -> str:
    return next(unit for unit in _UNIT_SECONDS if part[unit])
