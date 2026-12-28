"""Second Brain inside AI Suite: the store, its LLM API and its background jobs, set up from the Memory subentry.

A store that cannot be used turns memory off alone, with a repair issue, so the entry's agents keep working; an
offline one is looked for again when a turn needs memory (waiting.py) instead of HA retrying the whole entry.
"""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from homeassistant.components.conversation.chat_log import async_subscribe_chat_logs
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir, llm
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started

from ..agent.settings import CONF_OWN_TOOLS
from ..const import DOMAIN
from .analyzer import TurnAnalyzer
from .background import RunFailed, background_client, memory_subentry, subentry_of
from .consolidator import Consolidator
from .const import (
    BRAIN_API_ID,
    CONF_CONSOLIDATE_EFFORT,
    CONF_CONSOLIDATE_ENABLED,
    CONF_CONSOLIDATE_TIME,
    CONF_LEARN_TIME,
    CONF_SELF_IMPROVE_EFFORT,
    CONF_STORE_LOCATION,
    DEFAULT_CONSOLIDATE_TIME,
    DEFAULT_LEARN_TIME,
    DEFAULT_SELF_IMPROVE_EFFORT,
    LOGGER,
    SUBENTRY_LIBRARIAN,
    SUBENTRY_MEMORY,
    SUBENTRY_SELF_IMPROVE,
)
from .learner import RuleLearner
from .llm_api import FAILING_ISSUE, BrainAPI
from .store import Store
from .store_location import unsafe_store_location
from .suggestions import RuleReview, async_forget
from .waiting import WaitingBrainAPI

STORE_ISSUE = "store_unavailable"
STORE_OFFLINE_ISSUE = "store_offline"
API_TAKEN_ISSUE = "memory_api_taken"


@dataclass(slots=True)
class Brain:
    """Memory as set up for the entry: its LLM API, its store and the jobs its features add."""

    api: BrainAPI | WaitingBrainAPI
    store: Store
    review: RuleReview | None = None  # None while the store is away
    consolidator: Consolidator | None = None
    learner: RuleLearner | None = None
    analyzer: TurnAnalyzer | None = None

    @callback
    def turn_started(self) -> None:
        """A user is waiting for an answer: background work leaves the text model to the turn."""
        if self.analyzer is not None:
            self.analyzer.yield_to_user()

    @callback
    def states_sent(self, conversation_id: str, states: str) -> None:
        """The conversation's running turn got these live states with its request: its review needs them."""
        if self.analyzer is not None:
            self.analyzer.states_sent(conversation_id, states)


async def async_setup_brain(hass: HomeAssistant, entry: ConfigEntry) -> Brain | None:
    """Set up memory when the Memory subentry exists; None without it or when its store cannot be used."""
    ir.async_delete_issue(hass, DOMAIN, FAILING_ISSUE)  # counted again from here, if rules are compiled at all
    brain = await _set_up(hass, entry)
    if brain is None:
        async_forget(hass)  # the answers would have nowhere to go
    return brain


async def _set_up(hass: HomeAssistant, entry: ConfigEntry) -> Brain | None:
    memory = memory_subentry(entry)
    if memory is None:
        for issue_id in (STORE_ISSUE, STORE_OFFLINE_ISSUE, API_TAKEN_ISSUE):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
        return None
    root = await hass.async_add_executor_job(_resolved, memory.data[CONF_STORE_LOCATION])
    store = Store(hass, root)
    if (unsafe := await hass.async_add_executor_job(unsafe_store_location, hass, str(root))) is not None:
        LOGGER.warning("memory is off: %s", unsafe)
        _raise_issue(hass, STORE_ISSUE, problem=unsafe)
        return None
    ir.async_delete_issue(hass, DOMAIN, STORE_ISSUE)
    if await _offline(memory, store):
        LOGGER.warning("memory is waiting: store not found at %s (network share offline?)", root)
        _raise_issue(hass, STORE_OFFLINE_ISSUE, path=str(root))
        waiting = WaitingBrainAPI(hass, store, entry)
        return Brain(waiting, store) if _register(hass, entry, waiting) else None
    ir.async_delete_issue(hass, DOMAIN, STORE_OFFLINE_ISSUE)

    await store.async_setup()
    _record_store_initialized(hass, entry, memory, store)

    api = BrainAPI(hass, store, entry)
    if not _register(hass, entry, api):
        return None
    @callback
    def _compile_ahead(_hass: HomeAssistant | None = None) -> None:
        entry.async_create_background_task(hass, api.async_compile_ahead(), "ai_suite_compile_rules")

    entry.async_on_unload(store.listen_rules_changed(_compile_ahead))
    # Rules stored by another compiler version (an update) are compiled again before the first request needs them;
    # once Home Assistant has started, as the compile reads the home's devices.
    entry.async_on_unload(async_at_started(hass, _compile_ahead))
    review = RuleReview(hass, entry, store)
    brain = Brain(api, store, review, consolidator=_setup_consolidator(hass, entry, store))
    if self_improvement := _setup_self_improvement(hass, entry, store, review):
        brain.analyzer, brain.learner = self_improvement
    await review.async_update_issue()
    _check_setup_gaps(hass)
    return brain


def _resolved(path: str) -> Path:
    """The store's folder with links followed; this touches the file system, so it runs in the executor."""
    return Path(path).resolve()


async def _offline(memory: ConfigSubentry, store: Store) -> bool:
    """The store was set up here before and is gone now: a share offline, not an empty folder to seed."""
    return (
        bool(memory.data.get("initialized"))
        and str(store.root) == memory.data.get("initialized_path")
        and not await store.async_exists()
    )


def _register(hass: HomeAssistant, entry: ConfigEntry, api: llm.API) -> bool:
    """Serve memory's LLM API; False when another integration already serves its id."""
    try:
        entry.async_on_unload(llm.async_register_api(hass, api))
    except HomeAssistantError as err:
        LOGGER.error("memory is off: %s", err)
        _raise_issue(hass, API_TAKEN_ISSUE, api_id=api.id)
        return False
    ir.async_delete_issue(hass, DOMAIN, API_TAKEN_ISSUE)
    return True


def _raise_issue(hass: HomeAssistant, issue_id: str, **placeholders: str) -> None:
    ir.async_create_issue(
        hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.ERROR, translation_key=issue_id,
        translation_placeholders=placeholders,
    )


def _record_store_initialized(hass: HomeAssistant, entry: ConfigEntry, memory: ConfigSubentry, store: Store) -> None:
    if memory.data.get("initialized") and memory.data.get("initialized_path") == str(store.root):
        return
    hass.config_entries.async_update_subentry(
        entry, memory, data={**memory.data, "initialized": True, "initialized_path": str(store.root)}
    )


def _check_setup_gaps(hass: HomeAssistant) -> None:
    """Raise a repair issue while no conversation agent uses memory."""
    selected = any(
        SUBENTRY_MEMORY in (sub.data.get(CONF_OWN_TOOLS) or []) if other.domain == DOMAIN
        else BRAIN_API_ID in (sub.data.get("llm_hass_api") or [])
        for other in hass.config_entries.async_entries()
        for sub in other.subentries.values()
    ) or any(BRAIN_API_ID in (other.options.get("llm_hass_api") or []) for other in hass.config_entries.async_entries())
    _set_issue(hass, "no_agent_selected", not selected)


def _set_issue(hass: HomeAssistant, issue_id: str, present: bool) -> None:
    if present:
        ir.async_create_issue(
            hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=issue_id
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


def _hour_minute(value: str) -> tuple[int, int]:
    """Split a TimeSelector value ("HH:MM:SS") into (hour, minute)."""
    parts = value.split(":")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0


def _setup_self_improvement(
    hass: HomeAssistant, entry: ConfigEntry, store: Store, review: RuleReview
) -> tuple[TurnAnalyzer, RuleLearner] | None:
    """The per-turn review and the nightly pass that turns its notes into rules, if the feature is added."""
    subentry = subentry_of(entry, SUBENTRY_SELF_IMPROVE)
    if subentry is None or (client := background_client(hass, entry)) is None:
        return None
    effort = subentry.data.get(CONF_SELF_IMPROVE_EFFORT, DEFAULT_SELF_IMPROVE_EFFORT)
    analyzer = TurnAnalyzer(hass, entry, store, client, effort)
    entry.async_on_unload(async_subscribe_chat_logs(hass, analyzer.on_chat_log))
    learner = RuleLearner(hass, store, client, effort, review)
    _schedule(hass, entry, "learner", learner.async_run, subentry.data.get(CONF_LEARN_TIME, DEFAULT_LEARN_TIME))
    return analyzer, learner


def _setup_consolidator(hass: HomeAssistant, entry: ConfigEntry, store: Store) -> Consolidator | None:
    """The librarian, if the feature is added; its nightly run only when switched on (the action works either way)."""
    subentry = subentry_of(entry, SUBENTRY_LIBRARIAN)
    if subentry is None or (client := background_client(hass, entry)) is None:
        return None
    consolidator = Consolidator(
        hass, store, client, subentry.data.get(CONF_CONSOLIDATE_EFFORT, DEFAULT_SELF_IMPROVE_EFFORT)
    )
    if subentry.data.get(CONF_CONSOLIDATE_ENABLED, True):
        at = subentry.data.get(CONF_CONSOLIDATE_TIME, DEFAULT_CONSOLIDATE_TIME)
        _schedule(hass, entry, "librarian", consolidator.async_run, at)
    return consolidator


def _schedule(
    hass: HomeAssistant, entry: ConfigEntry, name: str, run: Callable[[], Coroutine[Any, Any, str]], at: str
) -> None:
    """Run the job daily at `at`, as a task of the entry, so an unload cancels a run still going."""
    hour, minute = _hour_minute(at)

    @callback
    def _start(_now: datetime) -> None:
        entry.async_create_background_task(hass, _scheduled_run(name, run), f"ai_suite_{name}")

    entry.async_on_unload(async_track_time_change(hass, _start, hour=hour, minute=minute, second=0))


async def _scheduled_run(name: str, run: Callable[[], Coroutine[Any, Any, str]]) -> None:
    try:
        summary = await run()
    except RunFailed as err:
        LOGGER.warning("%s changed nothing: %s", name, err)
        return
    LOGGER.info("%s: %s", name, summary)
