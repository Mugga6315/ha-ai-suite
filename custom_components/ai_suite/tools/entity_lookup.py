"""Which entity the model means, and how an answer names it."""

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

from ..home import area_name, entities_named, exposed_states
from .spec import ToolError

MAX_SIMILAR = 5


def entities_meant(hass: HomeAssistant, given: str, unexposed: bool) -> list[str]:
    """The entities the model may mean by an id, a name or an alias (home.entities_named), at least one.

    `unexposed`: unexposed entities may be read, and external statistic ids and ids without an entity (a deleted one's
    records) go to the recorder.
    """
    given = (given or "").strip()
    if unexposed and ":" in given and "." not in given:  # external statistic id
        return [given]
    named = entities_named(hass, given, exposed_only=False)
    if exposed := [entity_id for entity_id in named if async_should_expose(hass, conversation.DOMAIN, entity_id)]:
        return exposed
    if not unexposed:
        raise ToolError(f"No entity exposed to the assistant is called '{given}'.{_similar(hass, given)}", learn=True)
    return named or [given]


def only_one(hass: HomeAssistant, given: str, entity_ids: list[str]) -> str:
    """The one entity of `entity_ids`; a ToolError lists them when the name fits several."""
    if len(entity_ids) == 1:
        return entity_ids[0]
    raise ToolError(f"Several entities are called '{given}': {listed(hass, entity_ids)}. Call again with the id.")


def unknown_entity(hass: HomeAssistant, given: str) -> ToolError:
    """The error for an entity that neither Home Assistant nor the recorder has."""
    return ToolError(
        f"There is no entity '{given}', so nothing is known about it.{_similar(hass, given)}", learn=True
    )


def exists(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether Home Assistant has the entity, with a state or only registered."""
    return hass.states.get(entity_id) is not None or er.async_get(hass).async_get(entity_id) is not None


def _similar(hass: HomeAssistant, given: str) -> str:
    """The exposed entities that share the most words with what was given, as a hint; "" when none shares one."""
    wanted = set(slugify(given.rpartition(".")[2]).split("_"))
    shared = {
        state.entity_id: count for state in exposed_states(hass)
        if (count := len(wanted & {*state.entity_id.partition(".")[2].split("_"), *slugify(state.name).split("_")}))
    }
    best = sorted(shared, key=lambda entity_id: -shared[entity_id])[:MAX_SIMILAR]
    return f" Entities with a similar name: {listed(hass, best)}." if best else ""


def listed(hass: HomeAssistant, entity_ids: list[str]) -> str:
    """The entities with their names and rooms, for the model to choose from."""
    return ", ".join(
        f"{titled(hass, entity_id)}{f' in {area}' if (area := area_name(hass, entity_id)) else ''}"
        for entity_id in entity_ids
    )


def titled(hass: HomeAssistant, entity_id: str) -> str:
    """The entity's id with its name and kind, so an answer about another entity than the one meant shows."""
    if (state := hass.states.get(entity_id)) is None:
        return entity_id
    kind = state.attributes.get("device_class")
    return f"{entity_id} ({state.name}{f', {kind}' if kind else ''})"
