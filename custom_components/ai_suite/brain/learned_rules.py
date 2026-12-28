"""The learned rules as text: self_improving.md, and the part of the standing prompt that shows them."""

import re

from .note_text import body_of, clip_rules

# Injected into every prompt like rules.md, so searching it would surface it against itself.
SELF_IMPROVING_FILE = "self_improving.md"
# Opens the learned rules in the standing context; without_learned_rules finds them by it.
LEARNED_HEADING = "## Learned rules (auto, from past turns)"
_LEARNED_BLOCK = re.compile(rf"^{re.escape(LEARNED_HEADING)}.*\n(?:(?:- |\[\.\.\.).*\n?|\n)*", re.MULTILINE)
_BULLET = re.compile(r"[-*+](?:\s+|$)")


def learned_rules_of(text: str) -> list[str]:
    """The rules of self_improving.md, each once: every line of its body, with the indented lines that go on with it."""
    return list(dict.fromkeys(rule for rule, _ in _entries(body_of(text)) if rule))


def learned_text(text: str) -> str:
    """The rules of self_improving.md as a prompt shows them: one line each, however the file was written."""
    return "".join(f"- {rule}\n" for rule in learned_rules_of(text))


def learned_in_prompt(text: str, limit: int) -> str:
    """What a prompt shows of self_improving.md: its first rules, and how much is left out."""
    return clip_rules(learned_text(text), limit, SELF_IMPROVING_FILE)


def has_room_for(rule: str, text: str, limit: int) -> bool:
    """Whether a prompt would still show all of self_improving.md with this rule added."""
    return len(learned_text(text)) + rule_size(rule) <= limit


def rule_size(rule: str) -> int:
    """How many characters of a prompt the rule takes."""
    return len(f"- {rule}\n")


def with_replaced_rules(text: str, rules: set[str], new: str | None) -> str:
    """self_improving.md without these rules, `new` in the place of the first."""
    body, kept, placed = body_of(text), [], new is None
    for rule, written in _entries(body):
        if rule not in rules:
            kept.append(written)
        elif not placed:
            kept.append(f"- {new}\n")
            placed = True
    return text.removesuffix(body) + "".join(kept)


def without_learned_rules(prompt: str) -> str:
    """The system prompt without the auto-learned rules: judged by them, a turn would confirm a wrong one."""
    return _LEARNED_BLOCK.sub("", prompt)


def _entries(body: str) -> list[tuple[str, str]]:
    """Each rule with the lines it is written in; an empty line is an entry without a rule."""
    entries: list[tuple[str, str]] = []
    for line in body.splitlines(keepends=True):
        said = line.strip()
        goes_on = line[0].isspace() and said and not _BULLET.match(said)
        if goes_on and entries and entries[-1][0]:
            rule, written = entries[-1]
            entries[-1] = (f"{rule} {said}", written + line)
        else:
            entries.append((_BULLET.sub("", said, count=1) if _BULLET.match(said) else said, line))
    return entries
