"""Conversation agent: the decision model first, the text model or a fallback agent for the rest.

The INFO lines "<entity> decided ..." and "<entity> handoff (...)" are read by log tools, so their shape stays.
"""

import asyncio
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
import logging
import time
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_MODEL, Platform
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.chat_session import async_get_chat_session
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AiSuiteConfigEntry
from .agent.schedule import TIMER as TIMER_ENTRY
from .agent.settings import CONF_OWN_TOOLS, LoopSettings
from .agent.turn import HandOffNote, async_answer_turn, tool_sources
from .brain.const import SUBENTRY_MEMORY
from .brain.llm_api import BrainAPI
from .const import CONF_DECIDER_URL, DOMAIN, SUBENTRY_CONVERSATION
from .decider import command as decided, form
from .decider.api import (
    DONE,
    HAND_OFF_NOTE,
    TWO_TIMES_NOTE,
    DecisionClient,
    DecisionError,
    LLMClient,
    LLMError,
)
from .decider.decision import Candidate, previous_turn, state_text
from .decider.follow_up import (
    FOLLOW_UP_SECONDS,
    FOLLOWED,
    asks_for_the_light,
    continues_previous,
)
from .decider.household import PENDING, Household, covered_by, follow_all
from .decider.later import Timed, timed_order
from .decider.rule_subject import spares
from .decider.settings import DeciderSettings
from .decider.timer import TIMER
from .decider.turn import HandOff, Timings
from .entity import subentry_device
from .home import area_aliases, exposed_candidates, satellite_area
from .home_actions import HomeActions
from .languages import LANGUAGE_NAMES
from .llm_client import LLMServer
from .monitor import recorder
from .monitor.turn import async_recorded_turn, settings_text
from .tools.when import in_words

_LOGGER = logging.getLogger(__name__)
# Conversations whose last exchange is kept for follow-ups that refer to it; oldest dropped first.
MAX_REMEMBERED_CONVERSATIONS = 100
# Each turn is processed on its own; HA needs no limit on them.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: AiSuiteConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One conversation agent per conversation subentry."""
    for subentry in entry.get_subentries_of_type(SUBENTRY_CONVERSATION):
        async_add_entities([ConversationAgentEntity(entry, subentry)], config_subentry_id=subentry.subentry_id)


@dataclass(frozen=True, slots=True)
class _Previous:
    """A conversation's previous turn, for a request that continues it."""

    request: str
    exchange: str  # decision.previous_turn
    device: str | None  # the entity id of the one device it was about; None for none or several
    at: float  # time.monotonic()


@dataclass(slots=True)
class _Turn:
    """One request on the decision path, with what it reads once: the household's rules and the home."""

    user_input: conversation.ConversationInput
    timings: Timings
    language: asyncio.Task[str | None]  # the reply language's code, asked beside the form's first questions
    household: Household
    entities: list[Candidate]  # the exposed devices
    devices: dict[str, Candidate]  # the ones the form may name
    areas: dict[str, list[str]]


class ConversationAgentEntity(conversation.ConversationEntity):
    """An AI Suite agent: the decision model first (when on), then the text model or the fallback agent."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: AiSuiteConfigEntry, subentry: ConfigSubentry) -> None:
        """Read the agent's settings from its subentry."""
        self._entry = entry
        self._decider = DeciderSettings.from_subentry(subentry.data)
        self._text_model: str | None = subentry.data.get(CONF_MODEL)
        server = LLMServer.from_entry_data(entry.data)
        self._loop = (
            LoopSettings.from_subentry(
                subentry.data, thinking_switch=server.thinking_switch, cache_breakpoint=server.cache_breakpoint
            )
            if self._text_model
            else None
        )
        self._uses_memory = SUBENTRY_MEMORY in (subentry.data.get(CONF_OWN_TOOLS) or ())
        # The loop streams its reply into the chat log; HA's pipeline starts TTS from it after 60 characters, before
        # a long reply has ended.
        self._attr_supports_streaming = self._loop is not None
        self._attr_unique_id = subentry.subentry_id
        self._agent_id = subentry.subentry_id
        self._attr_device_info = subentry_device(subentry)
        self._previous: dict[str, _Previous] = {}  # by conversation id
        self._monitor_settings = settings_text(self._decider, self._loop, entry.data)  # the trace monitor's blob

    @property
    def supported_languages(self) -> Literal["*"]:
        """Any language: the decider hands off what its word lists do not cover."""
        return "*"

    async def async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        """Decide the request, or hand it off; recorded for the trace monitor when its export is on."""
        if (brain := self._entry.runtime_data.brain) is not None:
            brain.turn_started()
        if (monitor := self._entry.runtime_data.monitor) is None:
            return await self._async_process(user_input)
        return await async_recorded_turn(
            monitor, user_input, partial(self._async_process, user_input),
            agent_entity=self.entity_id, settings=self._monitor_settings,
        )

    async def _async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        if not self._decider.enabled:
            recorder.turn_path("loop")
            return await self._answer_with_loop(user_input)
        timings = Timings()
        household = await self._household_rules()
        # The language question runs beside the form's first questions: nothing before the results needs it.
        language = asyncio.create_task(self._reply_language(user_input))
        device = None  # a turn the text model answered may have used several: only code knows of exactly one
        try:
            response = await self._decide(user_input, timings, language, household)
        except HandOff as reason:
            code = await language
            timings.mark("handoff")
            result = await self._hand_off(user_input, code, reason, household)
            recorder.turn_path("handoff", str(reason))  # after it: an AI Suite agent it went to set a path too
            timings.mark("total")
            _LOGGER.info("%s handoff (%s) %s: %r", self.entity_id, reason, timings, user_input.text)
        else:
            code = await language
            timings.mark("decided")
            device = _one_device(response)
            await self._word_answer(user_input.text, response, code, household)
            timings.mark("answer")
            result = self._record(user_input, response)
            recorder.turn_path("decided")
            timings.mark("total")
            _LOGGER.info("%s decided %s: %r", self.entity_id, timings, user_input.text)
        finally:
            language.cancel()  # still running only when the turn failed otherwise
        self._remember(result, user_input.text, device)
        return result

    async def _reply_language(self, user_input: conversation.ConversationInput) -> str | None:
        """The code of the language the reply should be in.

        The decider's, the pipeline's when the decider is unsure; None when unknown.
        """
        question = form.LANGUAGE_CHECK
        try:
            code, p = await self._decision_client().choice(
                self._state(user_input), question["instructions"], question["criteria"]
            )
        except DecisionError:
            return None
        return form.reply_language(user_input.text, code, p, self._decider.threshold, user_input.language)

    async def _word_answer(
        self, user_text: str, response: intent.IntentResponse, language: str | None, household: Household
    ) -> None:
        """Replace the plain result sentence with the answer LLM's wording.

        On failure the result sentence stays: the action already ran, so a hand-off here would run it twice.
        """
        result = response.speech["plain"]["speech"]
        try:
            response.async_set_speech(
                await self._llm().say(user_text, result, LANGUAGE_NAMES.get(language or ""), household.answer_rules)
            )
        except LLMError as err:
            _LOGGER.warning("%s answer LLM failed, speaking the result sentence: %s", self.entity_id, err)

    def _remember(self, result: conversation.ConversationResult, text: str, device: str | None) -> None:
        """Keep the turn for the conversation's next one; `device`: the one device the decision path used."""
        if not result.conversation_id:
            return
        self._previous.pop(result.conversation_id, None)  # re-insert = newest
        self._previous[result.conversation_id] = _Previous(
            text, previous_turn(text, result.response.speech["plain"]["speech"]), device, time.monotonic()
        )
        while len(self._previous) > MAX_REMEMBERED_CONVERSATIONS:
            del self._previous[next(iter(self._previous))]

    def _record(
        self, user_input: conversation.ConversationInput, response: intent.IntentResponse
    ) -> conversation.ConversationResult:
        """Write the decided turn into HA's shared chat log, so a later hand-off sees it."""
        with (
            async_get_chat_session(self.hass, user_input.conversation_id, context=user_input.context) as session,
            conversation.async_get_chat_log(self.hass, session, user_input) as chat_log,
        ):
            recorder.conversation(session.conversation_id)
            chat_log.async_add_assistant_content_without_tools(
                conversation.AssistantContent(agent_id=user_input.agent_id, content=response.speech["plain"]["speech"])
            )
            return conversation.ConversationResult(response=response, conversation_id=session.conversation_id)

    async def _decide(
        self,
        user_input: conversation.ConversationInput,
        timings: Timings,
        language: asyncio.Task[str | None],
        household: Household,
    ) -> intent.IntentResponse:
        """The decision model answers the form; code checks it and HA runs it, with results in the reply language.

        A household rule that covers the request by its words hands it to the text model, which has the rule, unless the
        rule's effect is in the decider's terms: then code follows it (household.follow).
        """
        if household.pending:
            raise HandOff(household.uncompiled_reason)
        rules = household.all_triggered(user_input.text)
        if any(rule.effect is None for rule in rules):
            raise covered_by(rules)
        # A rule by its words may be about the time too.
        timed = timed_order(user_input.text) if self._text_model_has_schedule and not rules else None
        if timed is not None:
            user_input = replace(user_input, text=timed.text)
        entities = exposed_candidates(self.hass, household)
        turn = _Turn(user_input, timings, language, household, entities, form.devices_for_form(entities),
                     area_aliases(self.hass, household))
        filled = await self._form(turn, user_input)
        if filled.several_requests:
            if timed is not None:
                raise HandOff("several requests with a time")
            return await self._run_parts(turn, taken_back=filled.taken_back)
        if rules:
            filled = follow_all(rules, user_input.text, await language, filled)
        try:
            return await self._run_form(turn, filled, _in_language(user_input, await language), timed)
        except HandOff as reason:
            reason.state_question = filled.state_question if timed is None else None
            raise

    async def _form(
        self, turn: _Turn, user_input: conversation.ConversationInput, *, alone: bool = True
    ) -> form.Form:
        """The decider's form for the request; `alone`: it is the whole message, not one part of several."""
        last_device = self._last_device(turn, user_input) if alone else None
        filled = await form.decider_form(self._decision_client(), form.Request(
            self._state(user_input), user_input.text, turn.devices, turn.areas, self._decider.threshold, turn.language,
            turn.household.text or None, last_device,
        ))
        if filled.action == TIMER and not self._text_model_has_schedule:
            # Whoever takes the hand-offs could neither list nor cancel a timer started here.
            raise HandOff("timer: the agent that takes the hand-offs has no tools for it")
        if filled.action == TIMER and self._a_timer_runs:
            # The request may change that timer or answer a question about it: the text model sees the timers.
            raise HandOff("timer: one runs, the request may mean it")
        return filled

    @property
    def _text_model_has_schedule(self) -> bool:
        """Whether hand-offs go to the agent's own loop with tools: it then has the schedule's (agent/tools.py)."""
        if self._decider.fallback_agent is not None or self._loop is None:
            return False
        return bool(tool_sources(self.hass, self._loop.own_tools, self._loop.llm_apis))

    def _last_device(self, turn: _Turn, user_input: conversation.ConversationInput) -> str | None:
        """The form's label of the previous turn's device, when the request only continues that turn; else None.

        Raises HandOff when that turn fell under a household rule by its words, which the follow-up does not repeat.
        """
        if (device := self._device_before(user_input)) is None or not continues_previous(user_input.text):
            return None
        previous = self._previous[user_input.conversation_id or ""]
        if (rule := turn.household.triggered(previous.request)) is not None:
            raise HandOff(f"a household rule covers the turn it continues: {rule.text}")
        return next((label for label, candidate in turn.devices.items()
                     if candidate.entity_id == device and candidate.domain in FOLLOWED), None)

    def _device_before(self, user_input: conversation.ConversationInput) -> str | None:
        """The entity id of the one device the conversation's previous turn was about, while a request may mean it."""
        previous = self._previous.get(user_input.conversation_id or "")
        if previous is None or time.monotonic() - previous.at > FOLLOW_UP_SECONDS:
            return None
        return previous.device

    def _exchange_before(self, user_input: conversation.ConversationInput) -> str | None:
        """The conversation's previous exchange (decision.previous_turn); None on its first turn."""
        previous = self._previous.get(user_input.conversation_id or "")
        return previous.exchange if previous else None

    @property
    def _a_timer_runs(self) -> bool:
        return any(entry.kind == TIMER_ENTRY for entry in self._entry.runtime_data.schedule.pending())

    async def _run_parts(self, turn: _Turn, *, taken_back: bool) -> intent.IntentResponse:
        """Decide a message with several requests part by part.

        The answer model splits it (api.SPLIT_SYSTEM_PROMPT) and each part is decided alone; they run one after the
        other only when all are decided and none overlap, else the whole message hands off. `taken_back`: what the
        decider says of the whole message (Form.taken_back); the split drops the words that tell.
        """
        user_input = turn.user_input
        try:
            parts = await self._llm().split(user_input.text)
        except LLMError as err:
            raise HandOff(f"several requests: {err}") from err
        turn.timings.mark(f"split:{len(parts)}")
        if len(parts) < 2:
            raise HandOff("several requests: the split found one")
        here = satellite_area(self.hass, user_input.device_id)
        previous = self._exchange_before(user_input)
        language = await turn.language
        decided_parts = []
        followed_a_rule = False
        for part in parts:
            part_input = replace(user_input, text=part)
            filled = await self._form(turn, part_input, alone=False)
            filled = replace(filled, taken_back=taken_back or filled.taken_back)
            if filled.several_requests:
                raise HandOff(f"several requests: {part!r} is several again")
            if filled.action == TIMER:
                # Beside a timer, another part may be meant for when it rings: only the whole message tells.
                raise HandOff(f"several requests: {part!r} starts a timer")
            if rules := turn.household.all_triggered(part):
                filled, followed_a_rule = follow_all(rules, part, language, filled), True
            command = self._ruled_command(turn, filled, part, language, here, previous)  # before any part acts
            if isinstance(command, decided.Command) and command.step:
                # Whether the device reports a level shows only when the part runs, after the parts before it.
                raise HandOff(f"several requests: {part!r} changes a level by an amount")
            decided_parts.append((part_input, filled, command))
        if not followed_a_rule and (rule := turn.household.triggered(user_input.text)) is not None:
            raise HandOff(f"a household rule covers the message, none of its parts: {rule.text}")
        if decided.parts_overlap([command for _, _, command in decided_parts]):
            raise HandOff("several requests: two parts act on the same device")
        notes = []
        for part_input, filled, _ in decided_parts:
            response = await self._run_form(turn, filled, _in_language(part_input, language))
            notes.append(response.speech["plain"]["speech"])
        combined = intent.IntentResponse(language=user_input.language)
        combined.async_set_speech("\n".join(notes))
        return combined

    async def _run_form(
        self, turn: _Turn, filled: form.Form, user_input: conversation.ConversationInput, timed: Timed | None = None
    ) -> intent.IntentResponse:
        """The checked command of one request, run (`user_input`: the request in the reply language).

        `timed`: the time that was cut from the request; its command runs then.
        """
        turn.timings.mark(f"form:{filled.action}")
        language = user_input.language if user_input.language in LANGUAGE_NAMES else None
        command = self._ruled_command(
            turn, filled, user_input.text, language, satellite_area(self.hass, user_input.device_id),
            self._exchange_before(user_input), self._device_before(user_input),
        )
        if timed is not None:
            command = _at_its_time(turn.household, filled, command, timed)
        ask = partial(self._ask_sure, self._state(user_input))
        response = await HomeActions(
            self.hass, user_input, turn.timings, turn.entities, self._entry.runtime_data.schedule, ask
        ).async_run(command)
        if (state := self._device_state(command, response)) is not None:
            response.async_set_states([state])  # read back as the turn's device (_one_device)
        return response

    def _device_state(self, command: decided.Result, response: intent.IntentResponse) -> State | None:
        """The state of the one device the turn read or changed; None for a group, another result or a failure."""
        if isinstance(command, decided.Command):
            if not response.speech["plain"]["speech"].startswith(DONE):
                return None
        elif not isinstance(command, decided.Reading):
            return None
        target = command.target
        return self.hass.states.get(target.entity_id) if isinstance(target, Candidate) else None

    def _ruled_command(
        self, turn: _Turn, filled: form.Form, text: str, language: str | None, here: str | None, previous: str | None,
        previous_device: str | None = None,
    ) -> decided.Result:
        """The checked command (command.command) under the household rules about this kind of request.

        Code follows a rule whose effect is in the decider's terms (household.follow); any other is a HandOff.
        """
        household = turn.household
        rules = household.all_in_scope(filled.action, _kinds_changed(turn, filled, text), filled.names_room)
        if any(rule.effect is None and not rule.triggers for rule in rules):
            raise covered_by(rules)
        filled = follow_all([rule for rule in rules if rule.effect is not None], text, language, filled)
        command = decided.command(filled, turn.devices, text, here, previous, previous_device)
        target = getattr(command, "target", None)
        if target is not None:
            of_target = household.all_in_scope(filled.action, {target.domain}, filled.names_room)
            late = [rule for rule in of_target if rule not in rules]
            if follow_all([rule for rule in late if rule.effect is not None], text, language, filled) != filled:
                raise covered_by(late)  # the command is made: a rule that would change it is the text model's
            rules = [*rules, *late]
        if any(rule.effect is None and not spares(rule, target, text, turn.entities, turn.areas) for rule in rules):
            raise covered_by(rules)
        return command

    async def _ask_sure(self, state: str, question: dict) -> str:
        return await form.ask_sure(self._decision_client(), state, question, self._decider.threshold)

    async def _hand_off(
        self, user_input: conversation.ConversationInput, language: str | None, reason: HandOff, household: Household
    ) -> conversation.ConversationResult:
        """Hand the request to the fallback agent, or to the agent loop without one, with why and the reply language."""
        note = HAND_OFF_NOTE.format(reason=reason)
        # The agent's own loop has the rules in its system prompt.
        if self._decider.fallback_agent is not None and (rules := household.note_beside(user_input.text, str(reason))):
            note = f"{note} {rules}"
        if (
            self._text_model_has_schedule
            and (timed := timed_order(user_input.text)) is not None
            and timed.delay and timed.lasts
        ):
            delay, lasts = (in_words(timedelta(seconds=seconds)) for seconds in (timed.delay, timed.lasts))
            note = f"{note} {TWO_TIMES_NOTE.format(delay=delay, lasts=lasts)}"
        state_question = reason.state_question if decided.asks_only_for_now(user_input.text, language) else None
        hand_off = HandOffNote(note, language, state_question)
        if self._decider.fallback_agent is None:
            return await self._answer_with_loop(user_input, hand_off)
        extra = "\n".join(p for p in (user_input.extra_system_prompt, hand_off.text, hand_off.reply_in) if p)
        return await conversation.async_converse(
            self.hass,
            user_input.text,
            user_input.conversation_id,
            user_input.context,
            user_input.language,
            agent_id=self._decider.fallback_agent,
            device_id=user_input.device_id,
            satellite_id=user_input.satellite_id,
            extra_system_prompt=extra,
        )

    async def _answer_with_loop(
        self, user_input: conversation.ConversationInput, hand_off: HandOffNote | None = None
    ) -> conversation.ConversationResult:
        if self._loop is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_text_model",
                translation_placeholders={"entity_id": self.entity_id},
            )
        brain = self._entry.runtime_data.brain
        return await async_answer_turn(
            self.hass, self._entry.runtime_data.llm, self._loop, self._agent_id, self.entity_id, user_input,
            schedule=self._entry.runtime_data.schedule, hand_off=hand_off,
            on_states=brain.states_sent if brain is not None else None,
        )

    def _state(self, user_input: conversation.ConversationInput) -> str:
        return state_text(user_input.text, self._exchange_before(user_input))

    async def _household_rules(self) -> Household:
        """The household's rules as Second Brain compiles them for a decider (async_get_compiled_rules).

        None for an agent that does not use Memory. A failed read is a rule not compiled, so the turn hands off rather
        than act against it.
        """
        brain = self._entry.runtime_data.brain
        if not self._uses_memory or brain is None or not isinstance(brain.api, BrainAPI):
            return Household()
        try:
            return Household.parse(await brain.api.async_get_compiled_rules())
        except (OSError, HomeAssistantError) as err:
            _LOGGER.warning("%s could not read Second Brain's rules: %s", self.entity_id, err)
            return Household.parse([{"text": f"Second Brain's rules could not be read ({err})", "kind": PENDING}])

    def _decision_client(self) -> DecisionClient:
        return DecisionClient(
            async_get_clientsession(self.hass), self._entry.data[CONF_DECIDER_URL], self._decider.model
        )

    def _llm(self) -> LLMClient:
        model = self._decider.answer_model or self._text_model or ""
        return LLMClient(async_get_clientsession(self.hass), LLMServer.from_entry_data(self._entry.data), model)


def _kinds_changed(turn: _Turn, filled: form.Form, text: str) -> set[str]:
    """Every kind of device the request may change.

    A rule's limit must hold also where code takes another device than the decider named, or the decider named none.
    """
    action, device = form.ACTIONS.get(filled.action), turn.devices.get(filled.device)
    kinds = set(action.domains) if action is not None and len(action.domains) == 1 else set()
    if device is not None:
        kinds.add(device.domain)
    if filled.room_wide or asks_for_the_light(text):
        kinds.add(Platform.LIGHT)
    return kinds


def _at_its_time(household: Household, filled: form.Form, command: decided.Result, timed: Timed) -> decided.Later:
    """The command at the time cut from the request; HandOff when a household rule covers what ends it."""
    later = decided.at_its_time(command, timed)
    if later.ending is not None and (
        rules := household.all_in_scope(later.ending.action, {later.ending.target.domain}, filled.names_room)
    ):
        raise covered_by(rules)
    return later


def _one_device(response: intent.IntentResponse) -> str | None:
    """The entity id of the one device a decided turn read or changed (_run_form); None for none or several."""
    states = response.matched_states
    return states[0].entity_id if len(states) == 1 else None


def _in_language(
    user_input: conversation.ConversationInput, language: str | None
) -> conversation.ConversationInput:
    """The input in the reply language the decider named, the pipeline's when it named none.

    Results and HA's state words are then in it: in the pipeline's language, they would pull the reply into that one.
    """
    return replace(user_input, language=language) if language else user_input
