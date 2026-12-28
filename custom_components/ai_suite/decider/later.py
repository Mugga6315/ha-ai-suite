"""A command for later or for a while: code reads its time and cuts it out, the rest is a request like any other."""

from dataclasses import dataclass
import re

from ..languages import alternatives, merged, pattern
from .decision import spelled_out
from .directions import says_a_direction, says_on_or_off
from .orders import clauses, orders
from .timer import has_duration, names_a_timer, only_duration
from .turn import HandOff

_DELAY = re.compile(rf"\b{alternatives(lambda language: language.timers.delay)}\s+$", re.IGNORECASE)
_WHILE = re.compile(rf"\b{alternatives(lambda language: language.timers.for_a_while)}\s+$", re.IGNORECASE)
_OTHER_TIME = re.compile(rf"\b{alternatives(lambda language: language.timers.other_times)}\b", re.IGNORECASE)
_JOIN = re.compile(rf"\w\W+{alternatives(lambda language: language.timers.then)}\b", re.IGNORECASE)
_UNREAD = re.compile(rf"\b{alternatives(lambda language: language.timers.unread)}\b", re.IGNORECASE)
_DAY = pattern(lambda language: "|".join((
    language.days.tomorrow, language.days.day_after_tomorrow, language.days.weekend,
    rf"\b(?:{'|'.join(language.days.weekdays)})s?\b",
)))
_FOLLOWS = re.compile(rf"\W+{alternatives(lambda language: language.timers.follows)}\b", re.IGNORECASE)
_AFTER = re.compile(rf"\b{alternatives(lambda language: language.timers.after)}\s+$", re.IGNORECASE)
_BESIDE_ENDING = merged(lambda language: language.timers.ending)


@dataclass(frozen=True, slots=True)
class Timed:
    """An order without its times: when it starts, and for how long it holds."""

    text: str
    delay: int  # seconds from now, 0: now
    lasts: int = 0  # seconds from its start, 0: for good
    ending: str = ""  # the words that say what ends it; empty where only the time is said


def timed_order(text: str) -> Timed | None:
    """The order and its times when the text is one order with a delay, a duration or an ending; None for any other text."""
    text = spelled_out(text)
    if names_a_timer(text) or _OTHER_TIME.search(text):
        return None
    order, lasts, ending = _without_ending(text)
    if ending and not says_a_direction(order):
        return None
    if ending and not has_duration(order):
        return Timed(order, 0, lasts, ending) if _is_one_order(order) else None
    try:
        duration = only_duration(order)
    except HandOff:
        return None
    before, after = order[:duration.start], order[duration.end:]
    delay = _DELAY.search(before)
    said = delay or _WHILE.search(before)
    # A number behind the time may belong to it.
    if said is None or (ending and delay is None) or re.match(r"\s*\d", after):
        return None
    before = before[:said.start()].strip()
    if says_a_direction(before) and says_a_direction(after):  # a second order
        return None
    # Behind the time a comma may bring a second clause; behind a time that opens the text it does not.
    after = after.strip() if before else after.lstrip(" ,")
    rest = re.sub(r"\s+(?=[.,;!?])", "", f"{before} {after}").strip()
    if not _is_one_order(rest):
        return None
    return Timed(rest, 0, duration.seconds) if delay is None else Timed(rest, duration.seconds, lasts, ending)


def _is_one_order(text: str) -> bool:
    """Whether the text without its times is one order, and no time is left in it that code did not read."""
    beside = any(words.search(text) for words in (_JOIN, _UNREAD, _DAY))
    return len(clauses(text)) == 1 and not beside and orders(text)


def _without_ending(text: str) -> tuple[str, int, str]:
    """The text up to the words that say what ends the order, its seconds and words; the whole text without one.

    An ending says on or off and nothing that code does not know: any other word may be for another device.
    """
    for join in _FOLLOWS.finditer(text):
        said = text[join.end():]
        try:
            duration = only_duration(said)
        except HandOff:
            continue
        if (after := _AFTER.search(said[:duration.start])) is None:
            continue
        words = re.findall(r"\w+", f"{said[:after.start()]} {said[duration.end:]}".lower())
        ending = [word for word in words if word not in _BESIDE_ENDING]
        if len(ending) == 1 and says_on_or_off(ending[0]):
            return text[:join.start()], duration.seconds, ending[0]
    return text, 0, ""
