"""The agent loop: the text model answers in rounds until a round ends without tool calls.

A turn without a reply text is asked once more, without tools; still empty, it raises LLMServerError.
"""

from dataclasses import dataclass
import logging
from typing import Any

import openai

from homeassistant.components import conversation
from homeassistant.exceptions import HomeAssistantError

from ..const import DOMAIN
from ..monitor import recorder
from . import request
from .reply import deltas
from .settings import LoopSettings

_LOGGER = logging.getLogger(__name__)

# Rounds per turn. The last one may not call tools, so a model that keeps calling them still answers.
MAX_ROUNDS = 10
# Added to the newest tool result in the last round. Not a system message of its own: chat templates of several
# models accept a system message only at the start.
LAST_ROUND_NOTE = "\n\n[No tool calls are left in this turn. Answer the user now from the results you have.]"
# Asks again for a reply that held no text, in that request only: in the chat log it would count as the user's next
# question (request.recent) and stay in later turns. Without tools: a round with them could repeat an action.
EMPTY_REPLY_NOTE = "[Your reply was empty, so the user heard nothing. Answer the user now from the results you have.]"


class LLMServerError(HomeAssistantError):
    """The LLM server failed or answered with something the loop cannot use."""


@dataclass(frozen=True, slots=True)
class LoopTurn:
    """One turn the loop answers: the model it asks and the chat log it writes to."""

    client: openai.AsyncOpenAI
    settings: LoopSettings
    chat_log: conversation.ChatLog
    agent_id: str
    note: request.TurnNote | None  # what every round tells the model with the request
    from_device: bool  # a voice device or an app asked: it speaks the reply or shows it as it is


async def async_answer(turn: LoopTurn) -> None:
    """Add the model's answer to the chat log."""
    chat_log = turn.chat_log
    tools = request.tool_specs(chat_log.llm_api)
    for round_number in range(1, MAX_ROUNDS + 1):
        call = await request.build(turn.settings, chat_log, tools, turn.note)
        if round_number == MAX_ROUNDS:
            _make_last_round(call)
        recorder.round_opened(call)
        await _run_round(turn, call)
        if not chat_log.unresponded_tool_results:
            break
    if _empty_reply(chat_log):
        await _answer_again(turn, tools)


async def _answer_again(turn: LoopTurn, tools: list[dict[str, Any]]) -> None:
    """One more round without tools for a reply that held no text; LLMServerError when it is empty again."""
    _LOGGER.info("%s gave an empty reply, answering once more", turn.agent_id)
    recorder.retrying()
    call = await request.build(turn.settings, turn.chat_log, tools, turn.note)
    _ask_again(call)
    recorder.round_opened(call)
    await _run_round(turn, call)
    if _empty_reply(turn.chat_log):
        error = LLMServerError(translation_domain=DOMAIN, translation_key="empty_reply")
        recorder.turn_error("llm", error)
        raise error


def _ask_again(call: dict[str, Any]) -> None:
    """Make the request one without tools that tells the model its reply was empty."""
    call["tool_choice"] = "none"
    newest = call["messages"][-1]
    # Joined to a newest user message or tool result: several chat templates refuse two user messages in a row.
    if newest["role"] == "assistant":
        call["messages"].append({"role": "user", "content": EMPTY_REPLY_NOTE})
    else:
        call["messages"][-1] = request.with_text(newest, EMPTY_REPLY_NOTE)


def _empty_reply(chat_log: conversation.ChatLog) -> bool:
    """Whether the turn ends without a reply that has text."""
    last = chat_log.content[-1]
    return last.role != "assistant" or (not last.tool_calls and not (last.content or "").strip())


async def _run_round(turn: LoopTurn, call: dict[str, Any]) -> None:
    try:
        stream = await turn.client.chat.completions.create(**call, stream=True)
        reply = deltas(stream, turn.settings.strip_emojis, turn.from_device)
        async for content in turn.chat_log.async_add_delta_content_stream(turn.agent_id, reply):
            recorder.round_content(content)
    except openai.OpenAIError as err:
        _LOGGER.exception("The LLM server returned an error")
        recorder.round_failed(err)
        server_error = LLMServerError(translation_domain=DOMAIN, translation_key="llm_server_error")
        recorder.turn_error("llm", server_error)
        raise server_error from err


def _make_last_round(call: dict[str, Any]) -> None:
    call["tool_choice"] = "none"
    newest = call["messages"][-1]
    if newest["role"] == "tool":
        newest["content"] += LAST_ROUND_NOTE
