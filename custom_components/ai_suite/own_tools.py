"""What an agent uses of AI Suite's own tools: Memory and the tool sets, each a tick in the agent's settings.

An agent gets a tool set or Memory only by its tick: one on a cloud model would send the household's notes there.
"""

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant, callback

from .agent.settings import CONF_OWN_TOOLS
from .brain.const import BRAIN_API_ID, SUBENTRY_MEMORY
from .const import SUBENTRY_CONVERSATION
from .tools.api import TOOLS_API_ID
from .tools.sets import TOOL_SETS

_KINDS = (SUBENTRY_MEMORY, *TOOL_SETS)


def offered(entry: ConfigEntry) -> list[ConfigSubentry]:
    """What the entry has for its agents to use, each under the name the home sees on the entry."""
    return [subentry for kind in _KINDS for subentry in entry.get_subentries_of_type(kind)]


def own_apis(entry: ConfigEntry) -> set[str]:
    """The LLM APIs that serve these tools to other integrations' agents. Without Memory, its id is another's."""
    return {TOOLS_API_ID} | ({BRAIN_API_ID} if entry.get_subentries_of_type(SUBENTRY_MEMORY) else set())


@callback
def carry_over_ticks(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Turn the ticks of an earlier version, AI Suite's two LLM APIs, into ticks of what the entry has behind them."""
    behind = {
        TOOLS_API_ID: [subentry.subentry_type for subentry in offered(entry) if subentry.subentry_type in TOOL_SETS],
        BRAIN_API_ID: [SUBENTRY_MEMORY],
    }
    ours = own_apis(entry)
    for agent in list(entry.get_subentries_of_type(SUBENTRY_CONVERSATION)):
        selected = agent.data.get(CONF_LLM_HASS_API) or []
        ticks = [kind for api in selected if api in ours for kind in behind[api]]
        data: dict[str, Any] = {**agent.data, CONF_LLM_HASS_API: [api for api in selected if api not in ours]}
        hass.config_entries.async_update_subentry(entry, agent, data=data | ({CONF_OWN_TOOLS: ticks} if ticks else {}))
