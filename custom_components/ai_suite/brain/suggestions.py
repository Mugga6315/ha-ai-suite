"""What the self-improvement suggests until the user has decided: suggestions.md in the store, answered on the page.

Nothing in the file counts. A learned rule gets into self_improving.md, or out of it, only by the user's answer.
"""

from dataclasses import dataclass
from enum import StrEnum
import re
import unicodedata

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from ..const import DOMAIN, PAGE_PATH
from .background import subentry_of
from .const import LEARNER_GIT_EMAIL, LEARNER_GIT_NAME, LOGGER, SUBENTRY_SELF_IMPROVE
from .learned_rules import learned_rules_of
from .note_text import strip_bullet_prefix
from .store import Store

ISSUE = "learned_rules"
MAX_WAITING = 10  # suggestions without an answer; the pass adds none beyond, however many nights go by
MAX_RULE_CHARS = 500  # of a rule the user writes; every rule costs each request its length
# What starts a bullet, a heading or a quote: the readers of the files would take it for more than text.
_MARKS = re.compile(r"^(?:[-*+#>]+(?:\s+|$))+")
_HEAD = """---
title: suggestions
tags: [suggestions]
---
What the self-improvement suggests. Nothing here counts: you answer on the Learned rules page (Settings > Devices &
services > AI Suite, Configure on Self-improvement). Delete a line under "Rejected" or "Kept" to be asked about it again.
"""


class UnreadableError(Exception):
    """A file of the review cannot be read: broken by hand, or by its share."""


class Refusal(StrEnum):
    """Why an answer was not carried out: nothing was changed then."""

    CHANGED = "changed"  # a rule it names is not there any more: decided elsewhere, or edited
    NO_ROOM = "no_room"
    IN_USE = "in_use"  # another rule already says this, word for word
    EMPTY = "empty"
    TOO_LONG = "too_long"


class RefusedError(Exception):
    """An answer that cannot be carried out."""

    def __init__(self, reason: Refusal) -> None:
        """Say why."""
        super().__init__(reason)
        self.reason = reason


class Section(StrEnum):
    """The parts of the file, by their headings."""

    NEW = "Suggested rules"
    TAKE_BACK = "Learned rules to take back"
    UNASKED = "Learned rules in use that you were never asked about"
    REJECTED = "Rejected"
    KEPT = "Kept"


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A rule, and why it is suggested: the notes of failures.md behind a new one, the reason to take one back."""

    rule: str
    why: tuple[str, ...] = ()


type Suggestions = dict[Section, list[Suggestion]]


def parse(text: str) -> Suggestions:
    """The file's entries; a line that belongs to no entry is left out."""
    found: Suggestions = {section: [] for section in Section}
    section = None
    for line in text.splitlines():
        if line.startswith("## "):
            section = next((known for known in Section if known.value == line[3:].strip()), None)
        elif section is None:
            continue
        elif line.startswith("- "):
            found[section].append(Suggestion(line[2:].strip()))
        elif line.startswith("  - ") and found[section]:
            last = found[section][-1]
            found[section][-1] = Suggestion(last.rule, (*last.why, line[4:].strip()))
    return found


def render(suggestions: Suggestions) -> str:
    """The file's text; the sections without entries are left out."""
    parts = [_HEAD]
    for section in Section:
        if entries := suggestions[section]:
            lines = [f"- {entry.rule}\n" + "".join(f"  - {why}\n" for why in entry.why) for entry in entries]
            parts.append(f"## {section.value}\n\n{''.join(lines)}")
    return "\n".join(parts)


def same_rule(one: str, other: str) -> bool:
    """Whether two rules have the same words, however they are written."""
    return re.findall(r"\w+", one.casefold()) == re.findall(r"\w+", other.casefold())


def written_rule(text: str) -> str:
    """A rule the user wrote, as one line of plain text the store's files can hold. RefusedError when none is left."""
    line = " ".join("".join(char for char in text if char.isspace() or unicodedata.category(char) not in ("Cc", "Cs")).split())
    while (stripped := strip_bullet_prefix(_MARKS.sub("", line))) != line:
        line = stripped
    if not line:
        raise RefusedError(Refusal.EMPTY)
    if len(line) > MAX_RULE_CHARS:
        raise RefusedError(Refusal.TOO_LONG)
    return line


class RuleReview:
    """The suggestions waiting for the user's answer, the learned rules in use, and what an answer does.

    Every answer names its rules by their text and is refused (RefusedError) as a whole when one is not there any more.
    What it moves is written to its new place before it leaves the old one, so a failed write loses no rule.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, store: Store) -> None:
        """Review the learned rules of `store`; the notice about what waits belongs to `entry`."""
        self._hass = hass
        self._entry = entry
        self._store = store

    async def async_update_issue(self) -> None:
        """Bring the notice about what waits up to date; a file that cannot be read costs only the notice."""
        try:
            await self.async_show_issue()
        except UnreadableError as err:
            LOGGER.warning("the learned rules cannot be reviewed: %s", err)

    async def async_read(self) -> Suggestions:
        """The suggestions; those about a learned rule that is gone by now are left out. UnreadableError."""
        return entries_of(*await async_read_texts(self._store))

    async def async_suggest(self, new: list[Suggestion], take_back: list[Suggestion]) -> tuple[int, int]:
        """Add what the user has not been asked yet, up to MAX_WAITING; how many of each. The caller holds the lock."""
        found = await self.async_read()
        known = [*await self._learned(), *(entry.rule for section in (Section.NEW, Section.REJECTED) for entry in found[section])]
        asked = [entry.rule for section in (Section.TAKE_BACK, Section.KEPT) for entry in found[section]]
        room = MAX_WAITING - waiting(found)
        take_back = [entry for entry in take_back if entry.rule not in asked][:room]
        new = [entry for entry in new if not any(same_rule(entry.rule, rule) for rule in known)]
        new = new[:room - len(take_back)]
        found[Section.TAKE_BACK] += take_back
        found[Section.NEW] += new
        await self._write(found)
        return len(new), len(take_back)

    async def async_accept(self, rule: str, text: str | None = None) -> None:
        """A suggested rule counts from now on, as suggested or as the user wrote it."""
        wording = rule if text is None else written_rule(text)
        async with self._store.async_locked():
            found, _ = await self._read_named([rule], Section.NEW)
            entry = next(entry for entry in found[Section.NEW] if entry.rule == rule)
            await self._add(wording)
            await self._answer_notes(entry, f"rule accepted: {wording}")
            found[Section.NEW].remove(entry)
            _drop(found, Section.REJECTED, {wording})
            await self._finish(found, f"Suggested rule accepted by the user: {_changed(rule, wording)}")
        await self.async_update_issue()

    async def async_reject(self, rule: str) -> None:
        """A suggested rule never counts and is not suggested again."""
        async with self._store.async_locked():
            found, learned = await self._read_named([rule], Section.NEW)
            entry = next(entry for entry in found[Section.NEW] if entry.rule == rule)
            await self._answer_notes(entry, f"rule rejected: {rule}")
            found[Section.NEW].remove(entry)
            _put(found, Section.REJECTED, [rule])
            await self._write(found)
            if rule in learned:  # an accept that failed halfway put it in use
                await self._store.async_replace_self_improving_rules({rule})
            await self._commit(f"Suggested rule rejected by the user: {rule}")
        await self.async_update_issue()

    async def async_remove(self, rules: list[str]) -> None:
        """Learned rules go out of use and are not suggested again."""
        async with self._store.async_locked():
            found, _ = await self._read_named(rules)
            for section in (Section.UNASKED, Section.TAKE_BACK, Section.KEPT):
                _drop(found, section, set(rules))
            _put(found, Section.REJECTED, rules)
            await self._write(found)
            await self._store.async_replace_self_improving_rules(set(rules))
            await self._commit(f"Learned rules removed by the user: {' | '.join(rules)}")
        await self.async_update_issue()

    async def async_keep(self, rules: list[str]) -> None:
        """Learned rules stay in use; one the nightly pass wanted gone is not questioned again."""
        async with self._store.async_locked():
            found, _ = await self._read_named(rules)
            _put(found, Section.KEPT, [entry.rule for entry in found[Section.TAKE_BACK] if entry.rule in rules])
            for section in (Section.UNASKED, Section.TAKE_BACK):
                _drop(found, section, set(rules))
            await self._finish(found, f"Learned rules kept by the user: {' | '.join(rules)}")
        await self.async_update_issue()

    async def async_replace(self, rules: list[str], text: str) -> None:
        """One rule the user wrote stands for these learned rules from now on: an edit of one, a merge of several."""
        wording = written_rule(text)
        async with self._store.async_locked():
            found, learned = await self._read_named(rules)
            if any(same_rule(wording, rule) for rule in learned if rule not in rules):
                raise RefusedError(Refusal.IN_USE)
            if not await self._store.async_replace_self_improving_rules(set(rules), wording):
                raise RefusedError(Refusal.NO_ROOM)
            kept = any(entry.rule in rules for entry in found[Section.KEPT])
            for section in (Section.UNASKED, Section.TAKE_BACK, Section.KEPT):
                _drop(found, section, set(rules))
            if kept:
                _put(found, Section.KEPT, [wording])
            _drop(found, Section.REJECTED, {wording})
            await self._finish(found, f"Learned rules replaced by the user: {_changed(' | '.join(rules), wording)}")
        await self.async_update_issue()

    async def async_restore(self, rule: str) -> None:
        """A rejected rule counts from now on."""
        async with self._store.async_locked():
            found, _ = await self._read_named([rule], Section.REJECTED)
            await self._add(rule)
            _drop(found, Section.REJECTED, {rule})
            await self._finish(found, f"Rejected rule brought back by the user: {rule}")
        await self.async_update_issue()

    async def async_show_issue(self) -> None:
        """One repair issue while anything waits for an answer, with how much; left as it is while the store is away.

        One the user ignored stays ignored when its number changes: nothing counts without an answer.
        """
        if subentry_of(self._entry, SUBENTRY_SELF_IMPROVE) is None:
            async_forget(self._hass)
            return
        if not await self._store.async_exists():
            return
        count = waiting(found := await self.async_read()) + len(found[Section.UNASKED])
        if not count:
            async_forget(self._hass)
            return
        # Tied to the entry: Home Assistant hides it while the entry is disabled and deletes it with the entry.
        ir.async_create_issue(
            self._hass, DOMAIN, ISSUE, config_entry_id=self._entry.entry_id, is_fixable=False,
            learn_more_url=f"homeassistant://{PAGE_PATH}", severity=ir.IssueSeverity.WARNING, translation_key=ISSUE,
            translation_placeholders={"count": str(count), "page": f"/{PAGE_PATH}"},
        )

    async def _add(self, rule: str) -> None:
        """Learn the rule, unless one in the same words is there already."""
        if any(same_rule(rule, known) for known in await self._learned()):
            return
        if not await self._store.async_add_self_improving_rule(rule):
            raise RefusedError(Refusal.NO_ROOM)

    async def _answer_notes(self, entry: Suggestion, answer: str) -> None:
        for note in entry.why:
            await self._store.failures.async_acknowledge(note, answer)

    async def _learned(self) -> list[str]:
        return learned_rules_of((await async_read_texts(self._store))[1])

    async def _read_named(self, rules: list[str], section: Section | None = None) -> tuple[Suggestions, list[str]]:
        """The suggestions and the learned rules, which must hold all these rules: in that section, else in use."""
        await async_check_there(self._store)
        suggestions, learned = await async_read_texts(self._store)
        found = entries_of(suggestions, learned)
        in_use = learned_rules_of(learned)
        if not set(rules) <= set(in_use if section is None else (entry.rule for entry in found[section])):
            raise RefusedError(Refusal.CHANGED)
        return found, in_use

    async def _finish(self, suggestions: Suggestions, what: str) -> None:
        await self._write(suggestions)
        await self._commit(what)

    async def _write(self, suggestions: Suggestions) -> None:
        await self._store.async_write_suggestions(render(suggestions))

    async def _commit(self, what: str) -> None:
        await self._store.async_append_log(what)
        await self._store.async_commit_held(what, name=LEARNER_GIT_NAME, email=LEARNER_GIT_EMAIL)


async def async_check_there(store: Store) -> None:
    """UnreadableError while the store is away: its files would read as empty."""
    if not await store.async_exists():
        raise UnreadableError("the store is not there")


async def async_read_texts(store: Store) -> tuple[str, str]:
    """The texts of suggestions.md and self_improving.md. UnreadableError."""
    try:
        return await store.async_read_suggestions(), await store.async_read_self_improving()
    except (OSError, UnicodeDecodeError) as err:
        raise UnreadableError(f"suggestions.md or self_improving.md cannot be read: {err}") from err


def entries_of(suggestions: str, learned: str) -> Suggestions:
    """The entries of suggestions.md that still hold. Without the file, no learned rule was ever asked about."""
    in_use = learned_rules_of(learned)
    found = parse(suggestions)
    if not suggestions:
        found[Section.UNASKED] = [Suggestion(rule) for rule in in_use]
    for section in (Section.TAKE_BACK, Section.UNASKED):
        found[section] = [entry for entry in found[section] if entry.rule in in_use]
    return found


def _put(suggestions: Suggestions, section: Section, rules: list[str]) -> None:
    known = {entry.rule for entry in suggestions[section]}
    suggestions[section] += [Suggestion(rule) for rule in dict.fromkeys(rules) if rule not in known]


def _drop(suggestions: Suggestions, section: Section, rules: set[str]) -> None:
    suggestions[section] = [entry for entry in suggestions[section] if entry.rule not in rules]


def _changed(before: str, after: str) -> str:
    return after if before == after else f"{after} (before: {before})"


def waiting(suggestions: Suggestions) -> int:
    """How many suggestions of the nightly pass wait for an answer."""
    return len(suggestions[Section.NEW]) + len(suggestions[Section.TAKE_BACK])


@callback
def async_forget(hass: HomeAssistant) -> None:
    """Delete the repair issue: nothing waits, or nobody asks any more."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
