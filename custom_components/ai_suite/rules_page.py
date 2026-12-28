"""The page of the learned rules in Home Assistant, for administrators: its files, its panel and its commands.

The page shows and asks; what counts is decided by brain/suggestions.py.
"""

from collections.abc import Awaitable, Callable
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Any

import probatio

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.file import WriteError

from .brain.background import memory_subentry
from .brain.const import LOGGER
from .brain.rule_overview import async_overview
from .brain.suggestions import RefusedError, RuleReview, UnreadableError
from .const import DOMAIN, PAGE_PATH

_FOLDER = Path(__file__).parent / "page"
_RULE = probatio.Required("rule")
_RULES = {probatio.Required("rules"): probatio.All([str], probatio.Length(min=1))}

type _Answer = Callable[[RuleReview, dict[str, Any]], Awaitable[None]]
_ANSWERS: dict[str, tuple[dict, _Answer]] = {
    "accept": ({_RULE: str, probatio.Optional("text"): str},
               lambda review, msg: review.async_accept(msg["rule"], msg.get("text"))),
    "reject": ({_RULE: str}, lambda review, msg: review.async_reject(msg["rule"])),
    "keep": (_RULES, lambda review, msg: review.async_keep(msg["rules"])),
    "remove": (_RULES, lambda review, msg: review.async_remove(msg["rules"])),
    "replace": (_RULES | {probatio.Required("text"): str},
                lambda review, msg: review.async_replace(msg["rules"], msg["text"])),
    "restore": ({_RULE: str}, lambda review, msg: review.async_restore(msg["rule"])),
}


async def async_setup_page(hass: HomeAssistant) -> None:
    """Show the page and register its commands, once for as long as Home Assistant runs, loaded entry or not.

    Without a frontend there are only the commands.
    """
    if frontend.DOMAIN in hass.config.components:
        await _show_page(hass)
    websocket_api.async_register_command(hass, _websocket_rules)
    for name, (fields, answer) in _ANSWERS.items():
        websocket_api.async_register_command(hass, _answer_command(name, fields, answer))


async def _show_page(hass: HomeAssistant) -> None:
    digest = await hass.async_add_executor_job(_digest)
    await hass.http.async_register_static_paths([StaticPathConfig(_files_url(digest), str(_FOLDER), cache_headers=True)])
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PAGE_PATH, webcomponent_name=f"ai-suite-page-{digest}",
        module_url=f"{_files_url(digest)}/page.js", require_admin=True,
    )


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/rules"})
@websocket_api.require_admin
@websocket_api.async_response
async def _websocket_rules(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Everything the page shows."""
    connection.send_result(msg["id"], await _async_rules(hass))


def _answer_command(name: str, fields: dict, answer: _Answer) -> websocket_api.WebSocketCommandHandler:
    """The command that carries out one kind of answer and gives the rules as they are after it."""

    @websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/rules/{name}", **fields})
    @websocket_api.require_admin
    @websocket_api.async_response
    async def _websocket_answer(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
    ) -> None:
        if (review := _loaded_review(hass)) is None:
            connection.send_error(msg["id"], "unavailable", "The rules cannot be reached.")
            return
        try:
            await answer(review, msg)
        except RefusedError as err:
            connection.send_error(msg["id"], err.reason, f"Nothing was changed: {err.reason}")
            return
        except UnreadableError as err:
            LOGGER.warning("an answer about the learned rules was not carried out: %s", err)
            connection.send_error(msg["id"], "unavailable", "The rules cannot be reached.")
            return
        except (UnicodeDecodeError, OSError, WriteError) as err:
            LOGGER.warning("an answer about the learned rules failed: %s", err)
            connection.send_error(msg["id"], "failed", "The answer could not be saved.")
            return
        connection.send_result(msg["id"], await _async_rules(hass))

    return _websocket_answer


async def _async_rules(hass: HomeAssistant) -> dict[str, Any]:
    """The rules, or why there are none to show."""
    entry = _loaded_entry(hass)
    if entry is None:
        return {"status": "not_loaded"}
    brain = entry.runtime_data.brain
    if brain is None and memory_subentry(entry) is None:
        return {"status": "no_memory"}
    if brain is None or brain.review is None:
        return {"status": "store_away"}
    try:
        overview = await async_overview(hass, brain.store)
    except UnreadableError as err:
        LOGGER.warning("the learned rules cannot be shown: %s", err)
        return {"status": "unreadable" if await brain.store.async_exists() else "store_away"}
    return {"status": "ok", "learning": brain.learner is not None, **asdict(overview)}


@callback
def _loaded_entry(hass: HomeAssistant) -> ConfigEntry | None:
    return next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)


@callback
def _loaded_review(hass: HomeAssistant) -> RuleReview | None:
    """The review of the entry as loaded now: a reload replaces it."""
    entry = _loaded_entry(hass)
    brain = entry.runtime_data.brain if entry is not None else None
    return brain.review if brain is not None else None


def _files_url(digest: str) -> str:
    return f"/{DOMAIN}_page/{digest}"


def _digest() -> str:
    """Of the page's files, for their address: a browser keeps them for a month, a new version gets another address."""
    files = sorted(_FOLDER.glob("*.js"))
    return sha256(b"".join(file.name.encode() + file.read_bytes() for file in files)).hexdigest()[:12]
