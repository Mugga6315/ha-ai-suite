"""AI Suite's LLM API: the tools of every tool set the entry has, for any conversation agent that selects it."""

from collections.abc import Collection
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from ..const import DOMAIN
from . import calendar
from .sets import SUBENTRY_CALENDAR, TOOL_SETS
from .spec import RecordFailure

_LOGGER = logging.getLogger(__name__)

# Other integrations' agents (HA's own merge) prefix each tool with the API's slugged name; AI Suite's agents do not.
TOOLS_API_ID = DOMAIN
TOOLS_API_NAME = "AI Suite"


class ToolsAPI(llm.API):
    """The tools of the entry's tool sets, built for each request from the subentries as they are then."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, record_failure: RecordFailure | None,
        sets: Collection[str] = tuple(TOOL_SETS),
    ) -> None:
        """Serve the tool sets of `entry` that are among `sets`, by subentry type."""
        super().__init__(hass=hass, id=TOOLS_API_ID, name=TOOLS_API_NAME)
        self._entry = entry
        self._record_failure = record_failure
        self._sets = sets

    def of(self, sets: Collection[str]) -> ToolsAPI | None:
        """The same API with these tool sets alone, for an agent that uses some; None when the entry has none of them."""
        if not any(subentry.subentry_type in TOOL_SETS and subentry.subentry_type in sets
                   for subentry in self._entry.subentries.values()):
            return None
        return ToolsAPI(self.hass, self._entry, self._record_failure, sets)

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """Every tool set's tools; a set that fails to build costs only its own tools."""
        tools: list[llm.Tool] = []
        for subentry in self._entry.subentries.values():
            if subentry.subentry_type not in self._sets or (tool_set := TOOL_SETS.get(subentry.subentry_type)) is None:
                continue
            try:
                tools += tool_set.build(self.hass, self._entry, subentry.data, self._record_failure)
            except Exception:  # logged; another set's tools must survive a broken one
                _LOGGER.exception("tool set %s failed to build its tools, skipping it this turn", subentry.title)
        return llm.APIInstance(api=self, api_prompt="", llm_context=llm_context, tools=tools)


def async_setup_tools(hass: HomeAssistant, entry: ConfigEntry, record_failure: RecordFailure | None) -> None:
    """Serve AI Suite's LLM API for as long as the entry is loaded, and say when the calendars are not exposed."""
    entry.async_on_unload(llm.async_register_api(hass, ToolsAPI(hass, entry, record_failure)))
    calendar.check_exposed(hass, bool(entry.get_subentries_of_type(SUBENTRY_CALENDAR)))
