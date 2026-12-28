"""The nightly learning pass: failures.md in, suggestions for the user out (suggestions.py)."""
import asyncio
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from homeassistant.core import HomeAssistant

from ..llm_client import ChatClient, LLMError
from .background import RunFailed, effort_options
from .const import LEARNER_GIT_EMAIL, LEARNER_GIT_NAME, LOGGER
from .failures import Note, notes_of
from .learned_rules import learned_rules_of, learned_text, rule_size
from .note_text import body_of, strip_bullet_prefix
from .store import Store
from .suggestions import (
    MAX_WAITING,
    RuleReview,
    Section,
    Suggestion,
    Suggestions,
    UnreadableError,
    waiting,
)

MAX_ADDS = 3
MAX_REMOVES = 5
MIN_DAYS = 2  # a request tried again the same evening is one occasion, however many notes it left
MAX_NOTES = 200  # the newest: notes that never become a rule stay open, and the prompt must not grow with them
REQUEST_DAYS = 30  # how long a note no rule came from keeps the words of its request
LLM_TIMEOUT_SECONDS = 300
# The review's findings that may teach. The others are its reading of what the user meant, or cost only time: a rule from
# them would change what a request does, or make the model look less before it answers.
_TEACHING = frozenset({"false_claim", "denied_but_present", "rule_violation", "wrong_language"})
_UNSUPPORTED = f"rule(s) without notes from {MIN_DAYS} days that may carry one."

_SYSTEM = (
    "You turn a smart-home assistant's recorded mistakes into rules it reads "
    "before it acts. Return ONLY valid JSON, no markdown fences."
)

_PROMPT = """Below are the assistant's open notes, numbered: tool calls that failed, with the tool's own answer, and
turns a reviewer found wrong or wasteful (`review:...`). The reviewer is a model and can be mistaken; the user has
not seen the notes. You suggest which repeated problem becomes a rule; the user is asked before one counts or goes. A
rule is read before EVERY request, so a wrong one makes every day worse, and no rule is the normal result.

A note may stand for a rule only when it is marked [may become a rule]. A rule needs such notes of the same kind from
two different days or more: put their numbers in `evidence`. It says in one sentence what to do, for the whole kind of
request the notes share, in general words. It names a device or tool only when the notes are about just that one.

Never write a rule that
- says what a request of the user means, or makes the assistant ask back where it could act;
- stops it from checking: looking something up before saying it is missing or unknown, reading a state before a
  relative change, trying again after a failed call;
- forbids a note, device or tool because it was missing once: it can exist tomorrow;
- repeats a tool's description, one of the user's own instructions the notes do not show broken, or a current rule;
- says what a rule the user has rejected, or one that waits for the user's answer, says in other words;
- is a fact about the home (facts belong in the wiki).

**Take back rules that are wrong.** For each current learned rule that contradicts the user's own rules, the accepted
list or a tool's own answer in the notes, that the reviewer's notes show causing harm, that breaks the list above, or
that says the same as another one that stays, put its number into `rules_to_remove`, with one short sentence for the
user on `why`. Leave alone the ones the user has decided to keep. The user's rules are not yours to change.

**Mark what is handled.** Notes a current rule, one that waits for an answer or a rejected one already covers go into
`notes_handled` with a short `note`. The notes of a rule you suggest are marked for you. Leave every other note alone.

**At most {max_adds} rules to add and {max_removes} to remove per run**, else nothing is changed at all. All learned rules together may
have {budget} characters, {used} are used; what is beyond is never read, so remove before you add.

Return JSON only, no markdown fences:
{
  "rules_to_add": [
    {"text": "for energy statistics use sensor.energy_1, sensor.energy_today_1 has none", "evidence": [3, 7]}
  ],
  "rules_to_remove": [
    {"rule": 2, "why": "it contradicts your rule to answer in whole degrees"}
  ],
  "notes_handled": [
    {"notes": [4, 9], "note": "covered by the rule about plain text"}
  ]
}
If nothing is to change, return {"rules_to_add": [], "rules_to_remove": [], "notes_handled": []}."""


def _may_teach(note: Note) -> bool:
    """Whether the note may stand for a rule, not only against one."""
    return note.day is not None and _TEACHING.issuperset(note.findings)


class RuleLearner:
    """The nightly pass of self-improvement: repeated failures become suggested rules, wrong rules are questioned."""

    def __init__(
        self, hass: HomeAssistant, store: Store, client: ChatClient, effort: str, review: RuleReview
    ) -> None:
        """Learn into `review`, from `store`, with the background model at the given thinking effort."""
        self._hass = hass
        self._store = store
        self.review = review
        self._client = client
        self._effort = effort
        self._running = asyncio.Lock()
        self._checked: int | None = None  # what the last run was asked

    async def async_run(self) -> str:
        """Suggest rules from the open notes and question wrong ones; what it did, for the user.

        RunFailed when the run changed nothing: no usable answer, one over the caps, or unreadable suggestions.
        """
        if self._running.locked():
            LOGGER.info("Learner: already running, skipping")
            return "Learning already running."
        try:
            async with self._running:
                summary = await self._run_impl()
            await self.review.async_show_issue()
            count = waiting(await self.review.async_read())
        except UnreadableError as err:
            raise RunFailed(str(err)) from err
        if count:
            summary += f" {count} suggestion(s) wait for your answer on AI Suite's Learned rules page."
        return summary

    async def _run_impl(self) -> str:
        suggestions = await self.review.async_read()
        asked = {note for entry in suggestions[Section.NEW] for note in entry.why}
        await self._store.failures.async_forget_requests(
            (datetime.now(UTC) - timedelta(days=REQUEST_DAYS)).strftime("%Y-%m-%d"), asked
        )
        notes = [note for note in notes_of(await self._store.failures.async_read())
                 if not note.outdated and note.line not in asked][-MAX_NOTES:]
        learned = await self._store.async_read_self_improving()
        accepted = await self._store.async_read_not_a_defect()
        rules = await self._store.async_read_rules()
        if not any(map(_may_teach, notes)) and not learned_rules_of(learned):
            return "No open failures to learn from."
        if waiting(suggestions) >= MAX_WAITING:
            return "Nothing asked: enough is waiting."
        # Asked the same again every night, the model would one night answer with a rule.
        question = hash((learned, accepted, rules, str(suggestions), *notes))
        if question == self._checked:
            return "Nothing new since the last run."

        try:
            plan = await self._client.complete_json(
                _SYSTEM, self._build_prompt(notes, learned, accepted, rules, suggestions), timeout=LLM_TIMEOUT_SECONDS,
                temperature=0.3, response_format={"type": "json_object"}, **effort_options(self._effort),
            )
        except LLMError as err:
            raise RunFailed(f"the model gave no plan: {err}") from err

        to_add, unsupported = _supported_rules(plan.get("rules_to_add", []), notes)
        to_remove = _questioned(plan.get("rules_to_remove", []), learned_rules_of(learned))
        # The notes of a suggestion stay open until the user answers it, also when the model calls them handled.
        undecided = {note for _, evidence in to_add for note in evidence}
        handled = [
            (str(item.get("note", "")), cited) for item in plan.get("notes_handled", [])
            if (cited := [note for note in _picked(item.get("notes"), notes) if note not in undecided])
        ]
        if not to_add and not to_remove and not handled:
            self._checked = question
            return "Nothing to learn." if not unsupported else f"Dropped {unsupported} {_UNSUPPORTED}"

        # A model that wants to turn everything around is confused: over a cap, nothing is taken from it at all.
        if len(to_add) > MAX_ADDS:
            raise RunFailed(f"the model asked to add {len(to_add)} rules, at most {MAX_ADDS} are allowed")
        if len(to_remove) > MAX_REMOVES:
            raise RunFailed(f"the model asked to remove {len(to_remove)} rules, at most {MAX_REMOVES} are allowed")

        self._checked = question
        # Only now: a voice turn that remembers something must not wait for the model.
        async with self._store.async_locked():
            summary = await self._apply(to_add, to_remove, handled)
        return summary + (f" Dropped {unsupported} {_UNSUPPORTED}" if unsupported else "")

    async def _apply(
        self, to_add: list[tuple[str, list[Note]]], to_remove: list[Suggestion], handled: list[tuple[str, list[Note]]]
    ) -> str:
        """Write down the suggestions and mark the handled notes; the caller holds the store's lock."""
        added, taken_back = await self.review.async_suggest(
            [Suggestion(rule, tuple(note.line for note in evidence)) for rule, evidence in to_add], to_remove
        )
        marked = 0
        for why, notes in handled:
            for line in dict.fromkeys(note.line for note in notes):
                marked += await self._store.failures.async_acknowledge(line, why)
        summary = f"Suggested {added} new rule(s) and {taken_back} to take back, marked {marked} note(s) as handled."
        if added or taken_back or marked:
            await self._store.async_append_log(summary)
            await self._store.async_commit_held(
                f"learn: {summary}", name=LEARNER_GIT_NAME, email=LEARNER_GIT_EMAIL
            )
        return summary

    def _build_prompt(
        self, notes: list[Note], learned: str, accepted: str, rules: str, suggestions: Suggestions
    ) -> str:
        # replace, not format: the prompt's JSON examples are full of braces.
        numbers = {"{max_adds}": MAX_ADDS, "{max_removes}": MAX_REMOVES, "{budget}": self._store.rules_chars,
                   "{used}": len(learned_text(learned)) + sum(rule_size(entry.rule) for entry in suggestions[Section.NEW])}
        prompt = _PROMPT
        for name, number in numbers.items():
            prompt = prompt.replace(name, str(number))
        numbered = "\n".join(
            f"{number}. {'[may become a rule] ' if _may_teach(note) else ''}{note.line}"
            for number, note in enumerate(notes, 1)
        )
        parts = [prompt, f"\n\n## Open notes:\n\n```\n{numbered or '(none)'}\n```"]
        if body_of(rules).strip():
            parts.append(f"\n\n## The user's own rules (rules.md):\n\n```\n{body_of(rules)}\n```")
        if accepted.strip():
            parts.append(
                "\n\n## Reviewed and accepted by the user (not_a_defect.md) - "
                "NEVER turn any of these into a rule, and retract any current "
                f"rule that contradicts them:\n\n```\n{accepted}\n```"
            )
        if current := learned_rules_of(learned):
            listed = "\n".join(f"{number}. {rule}" for number, rule in enumerate(current, 1))
            parts.append(f"\n\n## Current learned rules (self_improving.md):\n\n```\n{listed}\n```")
        for heading, sections in (
            ("Learned rules the user has decided to keep, or is being asked about", (Section.KEPT, Section.TAKE_BACK)),
            ("Rules that wait for the user's answer", (Section.NEW,)),
            ("Rules the user has rejected", (Section.REJECTED,)),
        ):
            if entries := [entry.rule for section in sections for entry in suggestions[section]]:
                parts.append(f"\n\n## {heading}:\n\n```\n" + "\n".join(f"- {rule}" for rule in entries) + "\n```")
        return "".join(parts)


def _supported_rules(items: list, notes: list[Note]) -> tuple[list[tuple[str, list[Note]]], int]:
    """The rules with the notes that carry them, and how many had too few: checked here, not trusted to the prompt."""
    kept, dropped = [], 0
    for item in items:
        text = strip_bullet_prefix(" ".join(str(item.get("text", "")).split()))
        if not text:
            continue
        evidence = [note for note in _picked(item.get("evidence"), notes) if _may_teach(note)]
        if len({note.day for note in evidence}) < MIN_DAYS:
            LOGGER.info("Learner: dropping rule backed by %d note(s): %s", len(evidence), text)
            dropped += 1
            continue
        kept.append((text, evidence))
    return kept, dropped


def _questioned(items: list, learned: list[str]) -> list[Suggestion]:
    """The learned rules the model wants gone, each with its reason for the user."""
    found: dict[str, str] = {}
    for item in items:
        if isinstance(item, dict) and (rule := _picked([item.get("rule")], learned)):
            found.setdefault(rule[0], " ".join(str(item.get("why") or "").split()))
    return [Suggestion(rule, (why,) if why else ()) for rule, why in found.items()]


def _picked[T](numbers: object, listed: list[T]) -> list[T]:
    """The entries the model named by their number in the list, each once; a number it made up names none."""
    if not isinstance(numbers, Iterable) or isinstance(numbers, str):
        return []
    known = {str(number): entry for number, entry in enumerate(listed, 1)}
    return [known[number] for number in dict.fromkeys(map(str, numbers)) if number in known]
