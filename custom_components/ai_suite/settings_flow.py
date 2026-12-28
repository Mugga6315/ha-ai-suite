"""The add and change dialog of a subentry with one form: a tool set (tools/sets.py) or a Memory feature."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import probatio

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigSubentry,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .agent.settings import CONF_OWN_TOOLS
from .const import SUBENTRY_CONVERSATION

CONF_AGENTS = "agents"


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsForm:
    """A subentry's form: its fields, their check, and what must exist before it can be added."""

    subentry_type: str
    title: str
    fields: Callable[[dict], dict]  # the form's fields for the current values
    check: Callable[[HomeAssistant, dict], Awaitable[str | None]]  # why the values cannot be used, or None
    missing: Callable[[ConfigEntry], str | None] = lambda _entry: None  # the abort reason while something is not there
    for_agents: bool = False  # the agents use it by a tick of their own, so adding it asks which


class AgentToolsFlow(ConfigSubentryFlow):
    """The dialog of something the agents use by a tick of their own: adding it asks which, all ticked."""

    _added: SubentryFlowResult  # what the dialog creates once the agents are chosen

    async def _add(self, title: str, data: Mapping[str, Any]) -> SubentryFlowResult:
        """Create the subentry, after the question when the entry has an agent."""
        self._added = self.async_create_entry(title=title, data=data)
        return await self.async_step_agents() if self._agents() else self._added

    async def async_step_agents(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask which agents use it, and tick it for those."""
        agents = self._agents()
        if user_input is not None:
            self._tick(user_input.get(CONF_AGENTS) or [])
            return self._added
        options = [SelectOptionDict(value=agent.subentry_id, label=agent.title) for agent in agents]
        everyone = {"suggested_value": [agent.subentry_id for agent in agents]}
        return self.async_show_form(step_id="agents", data_schema=probatio.Schema({
            probatio.Optional(CONF_AGENTS, description=everyone): SelectSelector(
                SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
            )
        }))

    def _agents(self) -> list[ConfigSubentry]:
        return list(self._get_entry().get_subentries_of_type(SUBENTRY_CONVERSATION))

    def _tick(self, chosen: list[str]) -> None:
        """Have exactly these agents, by subentry id, use it: a tick may be left from an earlier time it was added."""
        kind = self.handler[1]
        for agent in self._agents():
            own = [other for other in agent.data.get(CONF_OWN_TOOLS) or () if other != kind]
            if agent.subentry_id in chosen:
                own.append(kind)
            if set(own) != set(agent.data.get(CONF_OWN_TOOLS) or ()):  # each change reloads the entry
                self.hass.config_entries.async_update_subentry(
                    self._get_entry(), agent, data={**agent.data, CONF_OWN_TOOLS: own}
                )


def settings_flow(form: SettingsForm) -> type[ConfigSubentryFlow]:
    """The dialog that adds the subentry once, and changes its settings."""

    class SettingsFlow(AgentToolsFlow):
        async def async_step_user(self, user_input: dict | None = None) -> SubentryFlowResult:
            entry = self._get_entry()
            if (reason := form.missing(entry)) is not None:
                return self.async_abort(reason=reason)
            # Once only: a second librarian would double the nightly schedule, a second tool set its tools.
            if entry.get_subentries_of_type(form.subentry_type):
                return self.async_abort(reason="already_configured")
            return await self._form(user_input)

        async def async_step_reconfigure(self, user_input: dict | None = None) -> SubentryFlowResult:
            return await self._form(user_input)

        async def _form(self, user_input: dict | None) -> SubentryFlowResult:
            reconfigure = self.source == SOURCE_RECONFIGURE
            step_id = "reconfigure" if reconfigure else "user"
            if user_input is None:
                current = dict(self._get_reconfigure_subentry().data) if reconfigure else {}
                return self.async_show_form(step_id=step_id, data_schema=probatio.Schema(form.fields(current)))
            if error := await form.check(self.hass, user_input):
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=probatio.Schema(form.fields(user_input)),
                    errors={"base": "cannot_connect"},
                    description_placeholders={"error": error},
                )
            if reconfigure:
                return self.async_update_and_abort(self._get_entry(), self._get_reconfigure_subentry(), data=user_input)
            if form.for_agents:
                return await self._add(form.title, user_input)
            return self.async_create_entry(title=form.title, data=user_input)

    return SettingsFlow
