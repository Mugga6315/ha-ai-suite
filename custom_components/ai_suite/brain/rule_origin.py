"""Where a learned rule comes from: its day and the mistakes behind it, as far as the store's files and git tell."""

from dataclasses import dataclass
import re

from .failures import FAILURES_FILE, Handled, handled_notes, note_of
from .learned_rules import SELF_IMPROVING_FILE
from .note_text import bullets_of

_ANSWERED = re.compile(r"rule (?:accepted|rejected): (?P<rule>.*)")
_ADDED_UNASKED = "rule added: "  # a version that did not ask marked the notes so, with its own wording of the rule


@dataclass(frozen=True, slots=True)
class Mistake:
    """A note of failures.md: what went wrong, on which day, and with which tool if one failed."""

    text: str
    day: str | None = None
    tool: str | None = None


@dataclass(frozen=True, slots=True)
class Origin:
    """The day a rule was added or answered, and the mistakes it came from; what nobody recorded is missing."""

    day: str | None = None
    mistakes: tuple[Mistake, ...] = ()


def mistake(line: str) -> Mistake:
    """A note of failures.md as the page shows it; another text as it is."""
    note = note_of(line)
    return Mistake(note.text, note.day, note.tool)


def answered(failures: str) -> dict[str, Origin]:
    """The rules the user accepted or rejected, by their exact text in the notes' marks."""
    found: dict[str, Origin] = {}
    for handled in handled_notes(bullets_of(failures)):
        if answer := _ANSWERED.fullmatch(handled.why):
            before = found.get(answer["rule"], Origin())
            found[answer["rule"]] = Origin(handled.day, (*before.mistakes, _mistake_of(handled)))
    return found


def _mistake_of(handled: Handled) -> Mistake:
    return Mistake(handled.note.text, handled.note.day, handled.note.tool)


def added(history: str) -> dict[str, Origin]:
    """The rules in use by the commit that added them (Store.async_read_rule_history).

    The mistakes only where the link is certain: the commit added this one rule, and its notes are marked for one rule.
    """
    found: dict[str, Origin] = {}
    for commit in history.split("\0")[1:]:
        head, _, diff = commit.partition("\n")
        day, _, parents = head.partition(" ")
        rules_in: set[str] = set()
        rules_out: set[str] = set()
        notes: list[Handled] = []
        for path, sign, text in _changed_bullets(diff):
            if path.endswith(f" b/memories/{SELF_IMPROVING_FILE}"):
                (rules_in if sign == "+" else rules_out).add(text)
            elif path.endswith(f" b/{FAILURES_FILE}") and sign == "+":
                notes += handled_notes([text])
        for rule in rules_out - rules_in:
            found.pop(rule, None)
        new = rules_in - rules_out
        marks = {handled.why for handled in notes if handled.why.startswith(_ADDED_UNASKED)}
        certain = len(new) == len(marks) == 1
        behind = [_mistake_of(handled) for handled in notes if handled.why in marks] if certain else []
        # The first commit takes in whatever was there: its day says nothing about a rule.
        found |= {rule: Origin(day if parents else None, tuple(behind)) for rule in new}
    return found


def _changed_bullets(diff: str) -> list[tuple[str, str, str]]:
    """The added and removed bullets of a diff without context: the file, "+" or "-", and the text with its indented lines."""
    path, found = "", []
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = line
        elif line.startswith(("+- ", "-- ")):
            found.append((path, line[0], line[3:].strip()))
        elif line.startswith(("+ ", "- ")) and found and found[-1][:2] == (path, line[0]):
            found[-1] = (path, line[0], f"{found[-1][2]} {line[1:].strip()}")
    return found
