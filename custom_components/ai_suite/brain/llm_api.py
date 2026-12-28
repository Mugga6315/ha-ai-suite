"""Memory's LLM API: the memory tools, the store's standing prompt, and the household rules for decision agents."""

import asyncio
import time

import aiohttp
import probatio

from homeassistant.components import conversation
from homeassistant.components.conversation.chat_log import current_chat_log
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir, llm

from ..agent.reply_check import RETRY_OPENS
from ..const import DOMAIN
from ..decider.household import PENDING
from ..decider.orders import forbids_for_now
from ..home import satellite_area
from ..issue_text import literal
from ..llm_client import LLMError
from ..tools.spec import READ_ONLY, ToolArgs, ToolError, ToolSpec, spec_tools
from .background import background_client
from .const import BRAIN_API_ID, BRAIN_API_NAME, LOGGER
from .note_text import body_of
from .rule_compiler import CompileError, async_compile_rule, home_context
from .store import Store

RECORD_FIELDS = ("text", "kind", "names", "triggers", "scopes", "effect", "examples")
NO_CONTEXT = {"room": None, "told": None}  # a hand-edited rule, or one told before a decision agent asked
# After a rule could not be compiled: the same request at once would fail the same way, and take the text model from the
# turns that are handed off meanwhile.
COMPILE_RETRY_SECONDS = 300
# A rule that still cannot be compiled this long after it first failed gets a repair issue: a restart of the LLM server
# is over by then.
FAILING_SECONDS = 600
FAILING_ISSUE = "rule_not_compiled"


class BrainAPI(llm.API):
    """The memory tools and the store's standing prompt, for every conversation agent that selects it."""

    def __init__(self, hass: HomeAssistant, store: Store, entry: ConfigEntry) -> None:
        """Serve the memory tools of `store`; `entry`'s Memory names the background model that compiles rules."""
        super().__init__(hass=hass, id=BRAIN_API_ID, name=BRAIN_API_NAME)
        self._store = store
        self._entry = entry
        self._compiling = asyncio.Lock()  # one compile of a new rule, however many turns ask at once
        self._retry_at = 0.0  # time.monotonic() before which failed rules are left alone
        self._failing_since: dict[str, float] = {}  # by rule, time.monotonic()

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """The standing prompt and the memory tools for this request."""
        return llm.APIInstance(
            api=self,
            api_prompt=await self._store.async_get_standing_context(),
            llm_context=llm_context,
            tools=spec_tools(MEMORY_TOOLS, self._store, self._store.failures.async_record),
        )

    async def async_get_compiled_rules(self) -> list[dict]:
        """The household's rules compiled for small decision models (rule_compiler.py).

        Never waits for the text model: a rule not compiled yet is "pending" and is compiled in the background.
        """
        compiled, missing = await self._store.async_read_compiled_rules()
        if not missing:
            self._show_failing({})
        elif not self._compiling.locked() and time.monotonic() >= self._retry_at:
            self._entry.async_create_background_task(self.hass, self._compile_missing(), "ai_suite_compile_rules")
        told = await self._store.async_read_rules_told()
        return [
            {**{field: record[field] for field in RECORD_FIELDS if field in record},
             "context": told.get(record["text"], NO_CONTEXT)}
            for record in [*compiled, *({"text": rule, "kind": PENDING} for rule in missing)]
        ]

    async def async_compile_ahead(self) -> None:
        """Compile the rules not compiled yet, so that a decision agent's next turn has them.

        Does nothing until a decision agent has asked for compiled rules, so other homes pay no extra model calls.
        """
        if await self._store.async_has_compiled_rules():
            await self._compile_missing()

    async def _compile_missing(self) -> None:
        """Compile and store the rules not compiled yet.

        One after the other: together they fill the server's slots, and a request handed off meanwhile waits for them.
        """
        async with self._compiling:
            compiled, missing = await self._store.async_read_compiled_rules()
            if not missing or (client := background_client(self.hass, self._entry)) is None:
                self._show_failing({})
                return
            home = home_context(self.hass)
            failed = {}
            for rule in missing:
                try:
                    compiled.append(await async_compile_rule(client, home, rule))
                except CompileError as err:
                    LOGGER.warning("could not compile a household rule: %s", err)
                    self._retry_at = time.monotonic() + COMPILE_RETRY_SECONDS
                    failed[rule] = _failure(err)
            await self._store.async_save_compiled_rules(compiled)
            self._show_failing(failed)

    @callback
    def _show_failing(self, failed: dict[str, str]) -> None:
        """Keep the repair issue to the rules that keep failing, each with its reason; without one, no issue."""
        now = time.monotonic()
        self._failing_since = {rule: self._failing_since.get(rule, now) for rule in failed}
        lasting = [rule for rule, since in self._failing_since.items() if now - since >= FAILING_SECONDS]
        if not lasting:
            ir.async_delete_issue(self.hass, DOMAIN, FAILING_ISSUE)
            return
        ir.async_create_issue(
            self.hass, DOMAIN, FAILING_ISSUE, config_entry_id=self._entry.entry_id, is_fixable=False,
            severity=ir.IssueSeverity.WARNING, translation_key=FAILING_ISSUE,
            translation_placeholders={"rules": "\n".join(f"- {literal(rule)}: {failed[rule]}." for rule in lasting)},
        )


def _failure(err: CompileError) -> str:
    """Why a rule could not be compiled, for the user."""
    if not isinstance(err.__cause__, LLMError):
        return "the text model could not translate it. Word it more simply, or split it into several rules"
    if isinstance(err.__cause__.__cause__, (aiohttp.ClientConnectionError, TimeoutError)):
        return "the LLM server could not be reached or did not answer in time"
    return "the LLM server gave no usable answer"


async def search_brain(_hass: HomeAssistant, store: Store, args: ToolArgs, _context: llm.LLMContext) -> str:
    """The matching notes with snippets, or the notes there are when nothing matches."""
    results = await store.async_search(args["query"])
    if not results:
        notes = await store.async_list_notes()
        if notes:
            return "No matches. Available notes:\n" + "\n".join(f"- {note}" for note in notes)
        return "No results found."
    lines = ["Search results:"]
    for result in results:
        if result.get("linked_from"):
            lines.append(f"- {result['path']} (linked from {result['linked_from']})\n  {result['snippet']}")
        else:
            lines.append(f"- {result['path']} (score: {result['score']})\n  {result['snippet']}")
    return "\n".join(lines)


async def read_note(_hass: HomeAssistant, store: Store, args: ToolArgs, _context: llm.LLMContext) -> str:
    """The note's text; an unknown path is the model's mistake."""
    try:
        return await store.async_read_note(args["path"])
    except (ValueError, FileNotFoundError) as err:
        raise ToolError(str(err), learn=True) from err


def _refuse_for_now() -> None:
    """ToolError when the user's message only says what not to do with a device now.

    Models store "don't lock the door" as a rule for good, whatever the tool's description says.
    """
    log = current_chat_log.get()
    # The reply check's request for another reply is a user message too.
    said = [entry.content for entry in log.content
            if isinstance(entry, conversation.UserContent) and not entry.content.startswith(RETRY_OPENS)] if log else []
    if said and forbids_for_now(said[-1]):
        raise ToolError(
            "Nothing was stored: the user says what not to do now, not that it is to last. Leave the device as it is and "
            "say so. If it may be meant for good, ask whether to remember it."
        )


async def add_memory(hass: HomeAssistant, store: Store, args: ToolArgs, context: llm.LLMContext) -> str:
    """Store the memory, with the room a rule was told in."""
    _refuse_for_now()
    slug = await store.async_add_memory(
        args["text"], args.get("topic"), why=args.get("why", ""), told_in=satellite_area(hass, context.device_id)
    )
    return f"Saved to memories/{slug}.md{await _unread_rules(store, slug)}"


async def _unread_rules(store: Store, slug: str) -> str:
    """What the user should know after a write to the rules that made them longer than a prompt shows; else empty."""
    if slug != "rules" or (length := len(body_of(await store.async_read_rules()))) <= store.rules_chars:
        return ""
    return (
        f", but the rules now have {length} characters and only the first {store.rules_chars} are read before each "
        "answer: the last ones may not be followed. Tell the user, and that rules no longer needed should be deleted."
    )


async def update_memory(hass: HomeAssistant, store: Store, args: ToolArgs, context: llm.LLMContext) -> str:
    """Replace the topic; a refused update is the model's mistake."""
    _refuse_for_now()
    try:
        slug = await store.async_update_memory(
            args["topic"], args["text"], why=args.get("why", ""), told_in=satellite_area(hass, context.device_id)
        )
    except ValueError as err:
        raise ToolError(str(err), learn=True) from err
    return f"Replaced memories/{slug}.md with the new text{await _unread_rules(store, slug)}"


async def forget(_hass: HomeAssistant, store: Store, args: ToolArgs, _context: llm.LLMContext) -> str:
    """Delete the memories; a refused delete is the model's mistake."""
    try:
        return await store.async_forget(args["topic"], args.get("containing"), why=args.get("why", ""))
    except ValueError as err:
        raise ToolError(str(err), learn=True) from err


MEMORY_TOOLS: tuple[ToolSpec[Store], ...] = (
    ToolSpec(
        name="search_brain",
        description=(
            "Search stored notes and memories by keywords. Returns note paths with "
            "snippets. Use before answering questions about the household or "
            "previously remembered facts. NOT for live or historical device data - "
            "sensor readings, energy, statistics and history come from get_statistics "
            "and get_history."
        ),
        parameters=probatio.Schema({probatio.Required("query"): str}),
        run=search_brain,
        annotations=READ_ONLY,
    ),
    ToolSpec(
        name="read_note",
        description="Read the full content of a note by path",
        parameters=probatio.Schema({probatio.Required("path"): str}),
        run=read_note,
        annotations=READ_ONLY,
    ),
    ToolSpec(
        name="add_memory",
        description=(
            "Add a NEW memory. THIS is the tool for 'remember that ...' - the only "
            "way to store something new, including into a topic that already exists "
            "(writing a new rule into 'rules' is add_memory, not update_memory). "
            "Appends a timestamped entry to memories/<topic>.md; "
            "existing entries are never changed or removed. If the user corrects or "
            "removes something already remembered, "
            "call update_memory instead - do NOT call add_memory. Pick the topic from "
            "what the fact is about, for example 'bins', 'garden', 'wifi'. Topic 'rules' is "
            "special and narrow: it is read on every turn and is ONLY for how YOU "
            "should answer or behave, for example 'give times in 24-hour format', 'give "
            "temperatures in whole degrees', 'for energy use sensor.energy_1'. Something a HUMAN does is a "
            "normal fact even when it repeats: 'the bin goes out on Tuesdays' and "
            "'the hedge is cut in September' are topics 'bins' and 'garden', NOT "
            "rules. Test: if you would not answer any differently because of it, it "
            "is not a rule."
            " Always pass 'why': one short clause on what in the conversation made you store this. It goes into the "
            "git history so a human can later see what prompted it."
        ),
        parameters=probatio.Schema(
            {probatio.Required("text"): str, probatio.Optional("topic"): str, probatio.Optional("why"): str}
        ),
        run=add_memory,
    ),
    ToolSpec(
        name="update_memory",
        description=(
            "NOT for storing something new - use add_memory for that, even when the "
            "topic already exists. This REPLACES ALL stored memories for a topic with "
            "new text, so everything you do not repeat is lost. Use ONLY when an "
            "existing entry must change or go away. A call that keeps every stored "
            "entry and appends one is refused. One call fully handles the update - do not also call "
            "add_memory. Pass plain text, one item per line - no bullets, no timestamps."
            " Always pass 'why': one short clause on what in the conversation made you change it. It goes into the "
            "git history so a human can later see what prompted it."
        ),
        parameters=probatio.Schema(
            {probatio.Required("topic"): str, probatio.Required("text"): str, probatio.Optional("why"): str}
        ),
        run=update_memory,
    ),
    ToolSpec(
        name="forget",
        description=(
            "Delete stored memories. Deletes the whole topic file, or only the "
            "entries containing the optional 'containing' text. Use when the user "
            "asks to forget or delete something remembered."
            " Always pass 'why': one short clause on what in the conversation made you delete it. It goes into the "
            "git history so a human can later see what prompted it."
        ),
        parameters=probatio.Schema(
            {probatio.Required("topic"): str, probatio.Optional("containing"): str, probatio.Optional("why"): str}
        ),
        run=forget,
    ),
)
