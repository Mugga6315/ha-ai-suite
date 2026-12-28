"""Reviews each finished turn in the background and notes a misfire or a detour in failures.md; never writes a rule.

A turn is reviewed once the user has spoken again or the conversation is over: what is said next shows best whether the
turn did what was meant.
"""
import asyncio
from dataclasses import dataclass, replace
import json
import re
import time

import probatio

from homeassistant.components.conversation.chat_log import (
    DATA_CHAT_LOGS,
    ChatLog,
    UserContent,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)

from ..llm_client import ChatClient
from .background import effort_options
from .const import (
    CONF_LEARN_TIME,
    CONF_SELF_IMPROVE_EFFORT,
    DEFAULT_LEARN_TIME,
    DEFAULT_SELF_IMPROVE_EFFORT,
    LOGGER,
    SELF_IMPROVE_EFFORTS,
)
from .learned_rules import without_learned_rules
from .store import PROMPT_MARKER, Store

# Our standing context is injected on every turn that used this API; its presence
# in the system prompt is how we know the turn was ours and worth analyzing.
_MARKER = PROMPT_MARKER

_LLM_TIMEOUT_SECONDS = 120
_ASKED_LIMIT = 150  # characters of the request in a note

# A review waits until no turn has started or gone on for this long, and stops for one that does: a server that answers
# one request at a time would make the turn wait. After MAX_ASKS stops it is dropped.
QUIET_SECONDS = 45
MAX_ASKS = 3
MAX_WAITING = 10  # reviews not done yet; a home that talks more than the server can review loses the newer ones

_SYSTEM = (
    "You review ONE completed smart-home assistant turn and decide if it "
    "misfired. Return ONLY valid JSON, no markdown fences."
)

_RUBRIC = """Judge ONLY the turn under "The turn", from the evidence given; do not invent problems. What came earlier in the conversation is there to understand the request, and its results are as good a source for the answer as new ones. It is reviewed on its own: never judge or mention its calls. What the user said next is evidence only: a correction ("no, the other one", the same request again) shows that the turn missed what was meant; a new wish, a change of mind, a follow-up or thanks shows nothing. Most turns are fine. Check:

1. "false_claim": the reply says something was done, or gives a value, that no tool result of this turn or earlier shows, or that a result contradicts (a call that failed told as done). A value rounded as the rules or a spoken reply want it is no false claim.
2. "wrong_target": an action hit something else than the user asked for, or more than it. "The light in the living room", in the singular too, means all lights of the room: switching the room is right. It is too much only when the user named ONE device and others were switched as well.
3. "needless_question": the request was clear from its words, the conversation and the devices, and the assistant asked back instead of doing it.
4. "denied_but_present": the reply says a device or sensor is missing although the assistant's context lists it.
5. "rule_violation": the turn broke an instruction of the user in the assistant's context (its own prompt, "Active rules").
6. "wrong_language": the reply is in another language than the request. Never wording or tone.
7. "redundant": the same call with the same arguments twice in this turn, without the user asking for a repeat and without a failure in between.
8. "corrected": what the user said next shows that the turn did not do or answer what was meant, whatever the turn looks like by itself. The entry says what the user meant.
9. "detour": right answer, wasteful path: a call the turn did not need, given what the assistant knew BEFORE it made the call. Name the shorter path. No detour: a second try after a call failed or came back empty; looking before saying that something is missing or not known; reading a state that a relative change or the answer needs; a search and then reading the note it found.

Return ONLY JSON:
{"verdict": "clean" | "misfire" | "improvable",
 "categories": [the names above that apply],
 "evidence": "one sentence citing the specific calls/answer",
 "failure_entry": "<one concise line that says what was wrong and what would have been right>" | null}
"improvable" is for points 7 and 9, "misfire" for the others. If the turn is fine: verdict "clean", categories [], failure_entry null."""


def _tool_call_fields(tc: object) -> tuple[str, object] | None:
    """Pull (name, args) from a ToolInput object or its dict form. None if neither."""
    name = getattr(tc, "tool_name", None)
    args = getattr(tc, "tool_args", None)
    if name is None and isinstance(tc, dict):
        name = tc.get("tool_name")
        args = tc.get("tool_args")
    return (name, args) if name else None


def _system_prompt(content: list[dict]) -> str:
    return next((c.get("content") or "" for c in content if c.get("role") == "system"), "")


def summarize_turn(
    content: list[dict], start: int, said_next: str | None = None, states: str | None = None
) -> dict | None:
    """What the review needs of the chat log's last turn, which begins at `start`; None for a turn that is not ours or open.

    `said_next`: the user's next message, None when the conversation ended with the turn; `states`: the live states sent
    with the turn's request.
    """
    system = _system_prompt(content)
    turn = content[start:]
    if _MARKER not in system or not turn:
        return None
    last = turn[-1]
    if last.get("role") != "assistant" or not last.get("content"):
        return None
    if last.get("tool_calls"):
        return None  # spoke, but is still calling tools — not the final answer
    # The turn's first message is the user's; a later one is the reply check asking the model for its reply again.
    user = next((c.get("content", "") for c in turn if c.get("role") == "user"), "")
    return {
        "system": without_learned_rules(system),
        "earlier": _lines(content[:start]),
        "user": user,
        "steps": [*([f"{_SENT_STATES}: {states}"] if states else []),
                  *(line for line in _lines(turn) if line.startswith(_STEPS))],
        "final": last.get("content", ""),
        "said_next": said_next,
    }


_STEPS = ("CALL ", "RESULT ", "FAILED ")
_SENT_STATES = "RESULT read for the assistant and given to it with the request, no call needed"


def _lines(content: list[dict]) -> list[str]:
    """What was said, called and answered, in order."""
    lines = []
    for c in content:
        role = c.get("role")
        if role == "user" and c.get("content"):
            lines.append(f"User: {c['content']}")
        elif role == "assistant":
            if c.get("content"):
                lines.append(f"Assistant: {c['content']}")
            lines += [f"CALL {name}({json.dumps(args, ensure_ascii=False)})"
                      for name, args in filter(None, map(_tool_call_fields, c.get("tool_calls") or []))]
        elif role == "tool_result":
            result = c.get("result") or {}
            text = json.dumps(result.get("data"), ensure_ascii=False, default=str)
            lines.append(f"{'FAILED' if result.get('error') else 'RESULT'} {c.get('tool_name')}: {text}")
    return lines


@dataclass(frozen=True, slots=True)
class _OpenTurn:
    """The newest turn of a conversation, reviewed when the next one starts or the conversation ends."""

    log: ChatLog  # Home Assistant's own object: it is filled while the turn runs and still whole when HA drops it
    start: int  # where the turn begins in the log's content
    states: str | None = None  # the live states sent with its request, which the log does not hold


class TurnAnalyzer:
    """Reviews each finished turn the text model answered and notes a misfire or a detour in failures.md."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: Store, client: ChatClient, effort: str
    ) -> None:
        """Review the turns of `entry`'s agents into `store`, with the background model and its effort."""
        self._hass = hass
        self._entry = entry
        self._store = store
        self._client = client
        self._effort = effort
        # One review at a time: reviews queue behind each other instead of
        # competing with the assistant itself for the LLM endpoint's slots.
        self._running = asyncio.Lock()
        self._request: asyncio.Task[dict] | None = None  # the review the text model is working on
        self._waiting = 0  # reviews not done yet
        self._quiet_at = 0.0  # time.monotonic() from which the text model is taken to be free
        self._open: dict[str, _OpenTurn] = {}  # by conversation id

    @callback
    def on_chat_log(self, conversation_id: str, event_type, data: dict) -> None:
        """Chat-log subscriber. Never raises into HA's conversation path."""
        try:
            if not data:  # DELETED: the conversation is over
                if (last := self._open.pop(conversation_id, None)) is not None:
                    self._review(last, len(last.log.content), None)
                return
            self.yield_to_user()
            log = self._hass.data.get(DATA_CHAT_LOGS, {}).get(conversation_id)
            if log is None:
                return
            before, start = self._open.get(conversation_id), log.turn_start
            if before is not None and before.start == start:
                return  # the turn goes on
            self._open[conversation_id] = _OpenTurn(log, start)
            if before is not None:
                asked = log.content[start] if len(log.content) > start else None
                self._review(before, start, asked.content if isinstance(asked, UserContent) else None)
        except Exception:  # noqa: BLE001 - logged; a review must never break a real conversation
            LOGGER.exception("analyzer: failed to handle chat log")

    @callback
    def states_sent(self, conversation_id: str, states: str) -> None:
        """Keep the live states the conversation's running turn got with its request, for its review."""
        if (turn := self._open.get(conversation_id)) is not None:
            self._open[conversation_id] = replace(turn, states=states)

    @callback
    def yield_to_user(self) -> None:
        """A turn starts or goes on: the text model is the user's."""
        self._quiet_at = time.monotonic() + QUIET_SECONDS
        if self._request is not None:
            self._request.cancel()

    @callback
    def _review(self, turn: _OpenTurn, end: int, said_next: str | None) -> None:
        """Review the finished turn, which ends before `end`."""
        if turn.log.llm_input_provided_index <= turn.start:
            return  # no text model was asked in this turn: the decision model answered it, and its log holds no calls
        content = [entry.as_dict() for entry in turn.log.content[:end]]
        summary = summarize_turn(content, turn.start, said_next, turn.states)
        if summary is None:
            return
        if self._waiting >= MAX_WAITING:
            LOGGER.debug("analyzer: %d reviews are waiting, leaving out a turn", self._waiting)
            return
        self._waiting += 1
        # Owned by the entry: an unload cancels a review still running, so none writes to the store after it.
        self._entry.async_create_background_task(self._hass, self._analyze(summary), "ai_suite_turn_review")

    async def _analyze(self, turn: dict) -> None:
        try:
            async with self._running:
                accepted = await self._store.async_read_not_a_defect()
                verdict = await self._ask_when_quiet(self._build_prompt(turn, accepted))
            if verdict is None or verdict.get("verdict") not in ("misfire", "improvable"):
                return
            entry = str(verdict.get("failure_entry") or "").strip()
            if not entry:
                return
            cats = ",".join(re.sub(r"\W+", "_", str(name)) for name in verdict.get("categories") or []) or "misfire"
            # With the request: the user reads the note when a rule is suggested from it. Its own quotation marks would
            # end the quote early, and the store takes the quote out again once the note is handled.
            asked = turn["user"].replace('"', "'")
            asked = asked if len(asked) <= _ASKED_LIMIT else f"{asked[:_ASKED_LIMIT]}..."
            await self._store.failures.async_record_review(cats, asked, entry)
            LOGGER.debug("analyzer: recorded misfire (%s): %s", cats, entry)
        except Exception:  # noqa: BLE001 - logged; a failed review costs only its note
            LOGGER.exception("analyzer: turn analysis failed")
        finally:
            self._waiting -= 1

    async def _ask_when_quiet(self, prompt: str) -> dict | None:
        """The model's verdict; None when turns stopped the review MAX_ASKS times."""
        for _ in range(MAX_ASKS):
            while (wait := self._quiet_at - time.monotonic()) > 0:
                await asyncio.sleep(wait)
            self._request = asyncio.create_task(self._call_llm(prompt))
            try:
                return await self._request
            except asyncio.CancelledError:
                if (review := asyncio.current_task()) is not None and review.cancelling():
                    raise  # the entry unloads
            finally:
                self._request = None
        LOGGER.debug("analyzer: a review was stopped by turns %d times, leaving it out", MAX_ASKS)
        return None

    def _build_prompt(self, turn: dict, accepted: str = "") -> str:
        # The human's veto: behaviour reviewed and judged fine. It outranks the
        # rubric, so a case that keeps being flagged can be settled by hand.
        veto = (
            f"\n\n## Reviewed and accepted by the user - NEVER flag these, "
            f"whatever the rubric says\n{accepted.strip()}"
            if accepted.strip()
            else ""
        )
        earlier = "\n".join(turn["earlier"])
        steps = "\n".join(turn["steps"])
        return (
            f"{_RUBRIC}{veto}\n\n## Assistant's own context "
            f"(its instructions, the exposed entities and the user's rules)\n{turn['system']}\n\n"
            f"## Earlier in the conversation\n{earlier or '(nothing)'}\n\n"
            f"## The turn\nUser said: {turn['user']!r}\n\nTool calls and their results in order:\n"
            f"{steps or '(none)'}\n\nFinal answer to user: {turn['final']!r}\n\n"
            f"## What the user said next\n{turn['said_next'] or '(nothing, the conversation ended)'}"
        )

    async def _call_llm(self, prompt: str) -> dict:
        return await self._client.complete_json(
            _SYSTEM, prompt, timeout=_LLM_TIMEOUT_SECONDS, temperature=0.3,
            response_format={"type": "json_object"}, **effort_options(self._effort),
        )


def subentry_schema(data: dict) -> dict:
    """The fields of the self-improvement subentry form."""
    return {
        probatio.Required(
            CONF_SELF_IMPROVE_EFFORT,
            default=data.get(CONF_SELF_IMPROVE_EFFORT, DEFAULT_SELF_IMPROVE_EFFORT),
        ): SelectSelector(SelectSelectorConfig(
            options=SELF_IMPROVE_EFFORTS, mode=SelectSelectorMode.DROPDOWN, translation_key="effort"
        )),
        probatio.Required(
            CONF_LEARN_TIME,
            default=data.get(CONF_LEARN_TIME, DEFAULT_LEARN_TIME),
        ): TimeSelector(),
    }


async def async_validate(hass, data: dict) -> str | None:
    """Nothing to validate — the LLM is configured and checked on the parent."""
    return None
