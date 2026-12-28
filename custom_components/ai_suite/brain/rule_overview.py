"""The learned rules as the page shows them: what waits, what is in use and read, what was rejected, and why."""

from dataclasses import dataclass

from homeassistant.core import HomeAssistant

from .learned_rules import (
    has_room_for,
    learned_in_prompt,
    learned_rules_of,
    learned_text,
)
from .rule_groups import similar_rules
from .rule_origin import Mistake, Origin, added, answered, mistake
from .store import Store
from .suggestions import (
    MAX_RULE_CHARS,
    Section,
    Suggestions,
    UnreadableError,
    async_check_there,
    async_read_texts,
    entries_of,
)


@dataclass(frozen=True, slots=True)
class Suggested:
    """A new rule. `fits`: a prompt has room for it."""

    rule: str
    mistakes: tuple[Mistake, ...]
    fits: bool


@dataclass(frozen=True, slots=True)
class InUse:
    """A learned rule in use.

    `read`: a prompt shows all of it. `asked`: the user has decided about it. `questioned`: why the nightly pass wants it
    gone, empty when it gave no reason; None while it does not.
    """

    rule: str
    read: bool
    asked: bool
    questioned: str | None
    origin: Origin


@dataclass(frozen=True, slots=True)
class Rejected:
    """A rule the user does not want. `fits`: a prompt has room for it."""

    rule: str
    fits: bool
    origin: Origin


@dataclass(frozen=True, slots=True)
class Overview:
    """Everything the page shows. The rules in use fill `used` characters, a prompt shows `room`."""

    suggested: list[Suggested]
    in_use: list[InUse]
    similar: list[list[str]]
    rejected: list[Rejected]
    kept: list[str]
    used: int
    room: int
    max_rule_chars: int = MAX_RULE_CHARS


async def async_overview(hass: HomeAssistant, store: Store) -> Overview:
    """The rules of the store. UnreadableError when it is away or a file cannot be read."""
    await async_check_there(store)
    history = await store.async_read_rule_history()
    async with store.async_locked():
        suggestions, learned = await async_read_texts(store)
        try:
            failures = await store.failures.async_read(only_open=False)
        except (OSError, UnicodeDecodeError) as err:
            raise UnreadableError(f"failures.md cannot be read: {err}") from err
    entries = entries_of(suggestions, learned)
    return await hass.async_add_executor_job(_overview, entries, learned, store.rules_chars, failures, history)


def _overview(entries: Suggestions, learned: str, room: int, failures: str, history: str) -> Overview:
    in_use = learned_rules_of(learned)
    read = set(learned_rules_of(learned_in_prompt(learned, room)))
    unasked = {entry.rule for entry in entries[Section.UNASKED]}
    questioned = {entry.rule: " ".join(entry.why) for entry in entries[Section.TAKE_BACK]}
    by_answer, by_commit = answered(failures), added(history)

    def origin(rule: str) -> Origin:
        commit, answer = by_commit.get(rule, Origin()), by_answer.get(rule, Origin())
        return Origin(commit.day or answer.day, answer.mistakes or commit.mistakes)

    return Overview(
        suggested=[
            Suggested(entry.rule, tuple(mistake(note) for note in entry.why), has_room_for(entry.rule, learned, room))
            for entry in entries[Section.NEW]
        ],
        in_use=[InUse(rule, rule in read, rule not in unasked, questioned.get(rule), origin(rule)) for rule in in_use],
        similar=similar_rules(in_use),
        rejected=[
            Rejected(entry.rule, has_room_for(entry.rule, learned, room), by_answer.get(entry.rule, Origin()))
            for entry in entries[Section.REJECTED]
        ],
        kept=[entry.rule for entry in entries[Section.KEPT] if entry.rule in in_use],
        used=len(learned_text(learned)),
        room=room,
    )
