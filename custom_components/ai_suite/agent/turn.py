"""A turn the text model answers: the agent's tools and prompt in the turn's chat log, the loop, and the reply check."""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, replace
import logging

import openai

from homeassistant.components import conversation
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.helpers.chat_session import async_get_chat_session

from ..brain.const import BRAIN_API_ID, SUBENTRY_MEMORY
from ..brain.llm_api import BrainAPI
from ..brain.waiting import WaitingBrainAPI
from ..const import AGENT_PLATFORM
from ..decider.turn import StateQuestion
from ..languages import LANGUAGE_NAMES
from ..monitor import recorder
from ..tools.api import TOOLS_API_ID, ToolsAPI
from . import reply_check
from .live_state import live_state
from .loop import LoopTurn, async_answer
from .request import TurnNote
from .schedule import Schedule
from .settings import LoopSettings
from .speech import CheckedSpeech
from .tools import AgentAPI, forget_failed_calls

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HandOffNote:
    """What the decider that handed a turn off tells whoever answers it."""

    text: str  # that a decider handed the request off, and why
    language: str | None = None  # the code of the reply language the decider named
    state_question: StateQuestion | None = None  # set when the request asks for a current state

    @property
    def reply_in(self) -> str | None:
        """The sentence that names the reply language; None when the decider named none."""
        return f"Reply in {LANGUAGE_NAMES[self.language]}." if self.language else None


def tool_sources(hass: HomeAssistant, own_tools: Collection[str], llm_apis: Iterable[str]) -> list[llm.API]:
    """The LLM APIs an agent takes its tools from, as far as Home Assistant has them now: AI Suite's own, then the others.

    Its own count only by their tick: an id left among the others from an earlier version must not hand out the notes.
    """
    available = {api.id: api for api in llm.async_get_apis(hass)}
    own: list[llm.API | None] = [available.get(BRAIN_API_ID) if SUBENTRY_MEMORY in own_tools else None]
    if isinstance(tool_sets := available.get(TOOLS_API_ID), ToolsAPI):
        own.append(tool_sets.of(own_tools))
    others = [api for api_id in llm_apis
              if not isinstance(api := available.get(api_id), BrainAPI | WaitingBrainAPI | ToolsAPI)]
    return [api for api in (*own, *others) if api is not None]


async def async_answer_turn(
    hass: HomeAssistant,
    client: openai.AsyncOpenAI,
    settings: LoopSettings,
    agent_id: str,
    entity_id: str,
    user_input: conversation.ConversationInput,
    schedule: Schedule | None = None,
    hand_off: HandOffNote | None = None,
    on_states: Callable[[str, str], None] | None = None,
) -> conversation.ConversationResult:
    """The text model's answer to the turn.

    `agent_id`: the agent's subentry; `hand_off`: the decider's note and reply language when it handed the turn off;
    `on_states`: called with the conversation's id and the live state sent with the request, which no chat log holds.
    """
    sources = tool_sources(hass, settings.own_tools, settings.llm_apis)
    # Home Assistant keeps a conversation's tools while their API's id stays: a changed choice needs another id.
    chosen = ".".join((agent_id, *settings.own_tools, *settings.llm_apis, *settings.hidden_tools))
    tools = AgentAPI(hass, chosen, sources, settings.hidden_tools, schedule) if sources else None
    with (
        async_get_chat_session(hass, user_input.conversation_id, context=user_input.context) as session,
        conversation.async_get_chat_log(hass, session, user_input) as chat_log,
    ):
        recorder.conversation(session.conversation_id)
        try:
            await chat_log.async_provide_llm_data(
                user_input.as_llm_context(AGENT_PLATFORM), tools, settings.prompt, user_input.extra_system_prompt
            )
        except conversation.ConverseError as err:  # HA's answer to it, returned: the turn's wrapper never sees it
            recorder.turn_error("setup", err)
            return err.as_conversation_result()
        if chat_log.llm_api:
            forget_failed_calls(chat_log.llm_api)
        recorder.system_parts(chat_log.llm_api.api_prompt if chat_log.llm_api else None, chat_log.extra_system_prompt)
        states = _asked_states(chat_log, hand_off)
        if states and on_states is not None:
            on_states(session.conversation_id, states)
        turn = LoopTurn(
            client, settings, chat_log, entity_id,
            note=_turn_note(chat_log, hand_off, states) if hand_off else None,
            from_device=bool(user_input.device_id or user_input.satellite_id),
        )
        if settings.reply_check:
            await _async_answer_checked(turn, user_input, hand_off.language if hand_off else None)
        else:
            await async_answer(turn)
        return conversation.async_get_result_from_chat_log(user_input, chat_log)


def _asked_states(chat_log: conversation.ChatLog, hand_off: HandOffNote | None) -> str | None:
    """The live state a handed-off request asks for; None when it asks for none or it is too long to send."""
    if hand_off is None or hand_off.state_question is None:
        return None
    return live_state(chat_log.hass, chat_log.llm_api, hand_off.state_question.room)


def _turn_note(chat_log: conversation.ChatLog, hand_off: HandOffNote, states: str | None) -> TurnNote:
    """The hand-off's note as the model reads it, after the states it asks for, bound to the turn's request."""
    asked = next(entry for entry in reversed(chat_log.content) if isinstance(entry, conversation.UserContent))
    note = " ".join(part for part in (hand_off.text, hand_off.reply_in) if part)
    return TurnNote(asked, f"{states}\n\n{note}" if states else note)


async def _async_answer_checked(
    turn: LoopTurn, user_input: conversation.ConversationInput, language: str | None
) -> None:
    """Answer the turn, the reply checked before the user hears it; on a fault the model answers once more.

    `language`: the reply language the decider named, which the model was told.
    """
    chat_log = turn.chat_log
    language = language or reply_check.language_of(user_input.text, user_input.language)

    def turn_so_far() -> reply_check.Turn:
        return reply_check.turn_of(chat_log, user_input.text, turn.note.text if turn.note else None)

    def passes(reply: str) -> bool:
        so_far = turn_so_far()  # in a turn that changed something no reply is asked for again
        return so_far.acted or not reply_check.faults(replace(so_far, reply=reply), language)

    with CheckedSpeech(chat_log, passes) as speech:
        await async_answer(turn)
        step = recorder.reply_check_opened()
        checked = turn_so_far()
        found = reply_check.faults(checked, language)
        recorder.reply_checked(step, language=language, reply=checked.reply, acted=checked.acted, faults=found)
        if not found or checked.acted:
            speech.tell_rest()
            return
    _LOGGER.info("%s reply check: %s, answering once more", turn.agent_id, ", ".join(f.check for f in found))
    recorder.retrying()
    await _answer_again(turn, reply_check.retry_request(found, speech.heard), speech.heard)


async def _answer_again(turn: LoopTurn, request: str, heard: str) -> None:
    """Have the model write its reply again; `heard`: the start of the faulty one, which the user knows already."""
    chat_log = turn.chat_log
    faulty = len(chat_log.content) - 1
    chat_log.async_add_user_content(conversation.UserContent(content=request))
    try:
        await async_answer(replace(turn, settings=_with_one_more_exchange(turn.settings)))
    finally:
        # Later turns read the conversation as the user had it, the exchanges an agent keeps counted right.
        del chat_log.content[faulty : faulty + 2]
    if heard and isinstance(reply := chat_log.content[-1], conversation.AssistantContent):
        chat_log.content[-1] = replace(reply, content=f"{heard.rstrip()} {reply.content}")


def _with_one_more_exchange(settings: LoopSettings) -> LoopSettings:
    """The settings for a retry: its request is a user message too, and request.recent counts exchanges by those."""
    if settings.max_history is None or settings.max_history < 0:
        return settings
    return replace(settings, max_history=settings.max_history + 1)
