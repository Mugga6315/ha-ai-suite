"""Whether a request orders a change: a decision model takes questions, reports and "don'ts" for orders."""

import re

from ..languages import alternatives, merged, pattern
from .directions import says_a_direction
from .locks import lock_direction

_START = pattern(lambda language: rf"(?:{language.orders.opening})\b\W*")
_IMPERATIVE = re.compile(rf"{alternatives(lambda language: language.orders.imperative)}\b", re.IGNORECASE)
_POLITE = pattern(lambda language: language.orders.polite)
_ASKS_OR_TELLS = re.compile(rf"\b{alternatives(lambda language: language.orders.asks_or_tells)}\b", re.IGNORECASE)
_CONDITION = re.compile(rf"\b{alternatives(lambda language: language.orders.condition)}\b", re.IGNORECASE)
_LEAVE = pattern(lambda language: language.orders.leave)
_OR_NOT = pattern(lambda language: language.orders.or_not)
_NOT_SO = pattern(lambda language: language.orders.not_so)
_LASTING = re.compile(rf"\b{alternatives(lambda language: language.orders.lasting)}\b", re.IGNORECASE)
_NEGATION = pattern(lambda language: language.requests.negation)
_QUESTION = pattern(lambda language: language.requests.question)
_STATE_OPENS = pattern(lambda language: rf"^\W*(?:(?:{language.orders.opening})\b\W*)*(?:{language.orders.state_opens})\b")
_STATE = re.compile(rf"\b{alternatives(lambda language: language.orders.state)}\b", re.IGNORECASE)
_BESIDE_STATE = merged(lambda language: language.orders.beside_state)


def orders(text: str) -> bool:
    """Whether the text tells or politely asks to change something now.

    An order with a verb of its own may come with a reason beside it, but with no condition.
    """
    if _CONDITION.search(text) or _OR_NOT.search(text):
        return False
    said_apart = clauses(text)
    order = next((clause for clause in said_apart if _IMPERATIVE.match(clause) or _POLITE.search(clause)), None)
    if order is None and text.rstrip().endswith("?"):
        return False
    said = _POLITE.sub(" ", order if order is not None else " ".join(said_apart))
    return not any(words.search(said) for words in (_LEAVE, _NEGATION, _ASKS_OR_TELLS))


def asks_for_a_state(text: str, names: str) -> bool:
    """Whether the text asks whether something is on, open or locked, and nothing beyond.

    `names`: what the home's devices and rooms are called; any other word may ask for more than the state.
    """
    if not (_STATE_OPENS.search(text) or text.rstrip().endswith("?")) or not _STATE.search(text):
        return False
    rest = _STATE.sub(" ", _STATE_OPENS.sub(" ", text))
    return _all_words(rest) - _BESIDE_STATE <= _all_words(names)


def _all_words(text: str) -> set[str]:
    """Every word, stopwords too: the verb of an order is one."""
    return set(re.findall(r"\w+", text.lower()))


def opens_with_a_verb(text: str) -> bool:
    """Whether the text opens with the verb of an order."""
    return _IMPERATIVE.match(_without_opening(text)) is not None


def without_asking(text: str) -> str:
    """The text without the polite words that open it."""
    return text[asked.end():].strip() if (asked := _POLITE.match(text)) else text


def without_degree(text: str) -> str:
    """The text without a "not so" or "not too", which only asks for less of something.

    Only for a request about a level: "nicht zu" also means "not closed".
    """
    return _NOT_SO.sub(" ", text)


def forbids(text: str) -> bool:
    """Whether the text says what not to do."""
    return _NEGATION.search(text) is not None


def forbids_for_now(text: str) -> bool:
    """Whether the text only says what not to do with a device, and nothing that makes it last."""
    if _LASTING.search(text) or _CONDITION.search(text) or not (says_a_direction(text) or lock_direction(text)):
        return False
    # How something usually is opens with neither the verb of an order nor the "don't".
    return any(forbids(clause) and (_IMPERATIVE.match(clause) or forbids(" ".join(clause.split()[:2])))
               for clause in clauses(text))


def only_asks(text: str) -> bool:
    """Whether every sentence of the text opens as a question."""
    return all(_QUESTION.search(sentence) for sentence in re.split(r"(?<=[.!?])\s+", text.strip()))


def clauses(text: str) -> list[str]:
    """What the text says between its punctuation marks, without the words that only open a request."""
    return [said for clause in re.split(r"[,.;!?]+", text) if (said := _without_opening(clause))]


def _without_opening(clause: str) -> str:
    clause = clause.strip()
    while opening := _START.match(clause):
        clause = clause[opening.end():]
    return clause
