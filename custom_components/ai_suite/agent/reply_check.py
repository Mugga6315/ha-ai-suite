"""The loop's reply is checked before the user hears it; on a fault the model answers once more, with its tools.

The retry runs only in a turn that changed nothing: a retry after an action repeats the action.
"""

from dataclasses import dataclass
import json
import re
from typing import Any

from homeassistant.components import conversation

from ..decider.decision import spelled_out
from ..languages import LANGUAGE_NAMES, LANGUAGES, alternatives, module_code
from ..languages.words import Language

LANGUAGE, NUMBERS, RAW = "language", "numbers", "raw"

_WORD = re.compile(r"[^\W\d_]+")
# The part of a request's words that names its language without another sign.
_CLEAR_SHARE = 0.3
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s")
_MONTH = alternatives(lambda language: language.time.months)
_WEEKDAYS = [name for language in LANGUAGES.values() for names in language.days.weekdays for name in names.split("|")]
_DAY = r"(?:3[01]|[12]\d|0?[1-9])"
_YEAR = r"(?:,?\s*(?:19|20)\d{2}\b)?"
_DAY_SUFFIX = rf"{alternatives(lambda language: language.time.day_suffix)}?"
_DAY_MONTH_LINK = rf"(?:{alternatives(lambda language: language.time.day_month_link)}\s+)?"
# Units that make a number directly after a month's name a reading, not a day, besides the languages' unit words:
# symbols no language owns and no sentence continues a date with.
_UNIT_SYMBOLS = r"[%°€$]|(?:[kMm]?Wh?|ppm|m[³3]|l|EUR|Euro|kg|km|hPa|mbar|lx|dB)\b"
_UNIT = (rf"(?:{_UNIT_SYMBOLS}|{alternatives(lambda language: language.time.time_units)}\b"
         rf"|{alternatives(lambda language: language.reads.degrees)}\b)")
# Dates and clock times are no readings: a day beside a month's name (a year may follow, a unit may not), a clock
# time, and an hour with an hour word or a range of them (a model may give a UTC hour local, so no result holds it).
_DATE_OR_TIME = re.compile(
    r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b"
    rf"|(?<![\w.,]){_DAY}{_DAY_SUFFIX}\s*{_DAY_MONTH_LINK}{_MONTH}\b{_YEAR}"
    rf"|\b{_MONTH}\s+{_DAY}(?![.,]\d){_DAY_SUFFIX}\b{_YEAR}(?!\s*{_UNIT})"
    rf"|\b(?:\d{{1,2}}\s*[--]\s*)?\d{{1,2}}\s*{alternatives(lambda language: language.time.clock)}(?!\w)",
    re.IGNORECASE,
)
# A day and month in figures looks like a value. It is a date only where the model saw that day and the text reads as
# one: after a weekday, or with its full stop when the sentence goes on.
_WEEKDAY = "|".join(sorted({name[:length] for name in _WEEKDAYS for length in (2, 3, len(name))}, key=len, reverse=True))
_SHORT_DATE = re.compile(
    rf"(?:(?P<weekday>(?i:\b(?:{_WEEKDAY})[.,]?\s+))|(?<![\w.,]))(?P<day>{_DAY})\.(?P<month>1[0-2]|0?[1-9])"
    rf"(?(weekday)(?:\.(?!\d)|(?=\s*[),:]))|\.(?=\s*[),:;–]|\s+(?:[a-zäöüß]|-\s)))(?!\s*(?i:{_UNIT}))"
)
_ISO_DATE = re.compile(r"\b\d{4}-(\d{2})-(\d{2})(?!\d)")
# A time window the reply names (a window word, a count and a time unit) is no reading. A duration that is a value
# still is: only window words count.
_TIME_WINDOW = re.compile(
    rf"\b{alternatives(lambda language: language.time.window)}\s+\d+\s*"
    rf"{alternatives(lambda language: language.time.time_units)}\b",
    re.IGNORECASE,
)
_ISO_SEPARATOR = re.compile(r"(?<=\d)T(?=\d)")
_SMALL_INT = 10  # counts, ordinals and list numbers are derived, not readings
_RAW = re.compile(r"<function[ =]|</?tool_call|<\|[a-z_\"]+\|?>|__intent__|home-control__|^\s*(done|not possible|"
                  r"nothing to do):|error handling api response|unable to get response",
                  re.IGNORECASE)
# Unit conversions people ask for, both ways: mi→km, in→cm, ft→m, lb→kg, gal→l, oz→g (°F↔°C apart).
_CONVERSIONS = (1.609344, 2.54, 0.3048, 0.45359237, 3.785411784, 28.349523125)


@dataclass(frozen=True)
class Turn:
    """The loop's turn as the checks see it."""

    reply: str
    messages: list[dict]  # what the model saw before its reply, earlier turns included
    acted: bool  # a tool ran that may write: one without HA's read_only annotation counts as writing


@dataclass(frozen=True)
class Fault:
    """One thing wrong with a reply: the check that found it, and the sentence that tells the model."""
    check: str
    text: str  # the fault, as a sentence for the model


def turn_of(chat_log: conversation.ChatLog, user_text: str, told: str | None = None) -> Turn:
    """The turn of `user_text` in the chat log, with the conversation before it: follow-ups use earlier results.

    `told`: what the loop told the model with the request (request.TurnNote); it counts as seen, not as user's words.
    """
    content = list(chat_log.content)
    reply = content[-1].content or "" if content and content[-1].role == "assistant" else ""
    while content and content[-1].role == "assistant" and not content[-1].tool_calls:
        content.pop()  # the reply itself
    start = max((i for i, c in enumerate(content) if c.role == "user" and c.content == user_text), default=0)
    tools = {tool.name: tool for tool in chat_log.llm_api.tools} if chat_log.llm_api else {}
    called = [call.tool_name for c in content[start:] if c.role == "assistant" for call in c.tool_calls or []]
    acted = any(name not in tools or not tools[name].annotations.read_only for name in called)
    messages = [_message(c) for c in content if c.role != "system" or c.content]
    if told:
        messages.append({"role": "system", "content": told})
    return Turn(reply, messages, acted)


def faults(turn: Turn, language: str | None) -> list[Fault]:
    """What is wrong with the reply; `language`: the code the reply should be in."""
    reply, seen = turn.reply, json.dumps(turn.messages, ensure_ascii=False)
    found = []
    if _RAW.search(reply):
        found.append(Fault(RAW, "Your reply was not plain text for the user: it held tool-call text or an internal "
                                "note, and a tool call written as text does not run."))
    if language and wrong_language(reply, language):
        found.append(Fault(LANGUAGE, f"The user spoke {LANGUAGE_NAMES[language]}; your reply is in another language."))
    if unplaced := invented_numbers(reply, seen):
        found.append(Fault(NUMBERS, f"These numbers in your reply appear in no tool result or device state: "
                                    f"{', '.join(unplaced)}. Do not state values you were not given."))
    return found


RETRY_OPENS = "Check of the reply above, before the user hears it:"


def retry_request(found: list[Fault], heard: str = "") -> str:
    """The message that asks for the reply again; `heard`: the start of the checked reply the user has heard by now."""
    told = " ".join([RETRY_OPENS, *(fault.text for fault in found)])
    if heard:
        return (f'{told} The user has heard only this part of it: "{heard.strip()}" Write what the user will hear after that '
                "part. Do not repeat the part, and do not refer to the rest of the reply above or apologize for it.")
    return (f"{told} Write the reply the user will hear instead. The user has not heard the reply above: do not refer to it "
            "or apologize for it.")


def _message(content: conversation.Content) -> dict[str, Any]:
    if content.role == "tool_result":
        data = json.dumps(content.result.data, ensure_ascii=False, default=str)
        return {"role": "tool", "tool_call_id": content.tool_call_id, "content": data}
    message: dict[str, Any] = {"role": content.role, "content": content.content or ""}
    if content.role == "assistant" and content.tool_calls:
        message["tool_calls"] = [
            {"id": call.id, "type": "function",
             "function": {"name": call.tool_name, "arguments": json.dumps(call.tool_args, ensure_ascii=False)}}
            for call in content.tool_calls
        ]
    return message


def language_of(text: str, pipeline: str) -> str | None:
    """The language of the user's words; None when they leave it open, and no reply is then held against one.

    Clear words count over the pipeline's language (a tag), the others only with it.
    """
    said = _WORD.findall(text)
    # A capital inside the text starts a name or a title, in any language.
    own = [word.lower() for index, word in enumerate(said) if index == 0 or word[0].islower()]
    known = {code: [word for word in own if _asks_in(language, word)] for code, language in LANGUAGES.items()}
    only = {code: [word for word in words if not any(word in other for other_code, other in known.items()
                                                     if other_code != code)] for code, words in known.items()}
    lead = max(only, key=lambda code: len(only[code]))
    if not only[lead] or any(words for code, words in only.items() if code != lead):
        return None
    telling = sum(map(_tells, only[lead]))
    clear = (telling > 1 or (telling and len(only[lead]) > 2)) and len(only[lead]) / len(said) >= _CLEAR_SHARE
    return lead if clear or lead == module_code(pipeline) else None


def _asks_in(language: Language, word: str) -> bool:
    return (word in language.function_words or word in language.stopwords
            or re.fullmatch(language.media.play, word) is not None)


def wrong_language(reply: str, language: str) -> bool:
    """Whether the reply is in another of our languages than `language`, by common words; one without a module passes."""
    if language not in LANGUAGES:
        return False
    words = _WORD.findall(reply.lower())
    common = {code: [word for word in words if word in known.function_words] for code, known in LANGUAGES.items()}
    return any(len(others) > len(common[language]) and any(map(_tells, others))
               for code, others in common.items() if code != language)


def _tells(word: str) -> bool:
    """Whether a common word is long enough to be of one language: many share the shortest ones (on, a, no, is)."""
    return len(word) > 2


def invented_numbers(reply: str, seen: str) -> list[str]:
    """Numbers in the reply that no value the model saw gives and no step of arithmetic makes."""
    # A number the user said is the same whether it was transcribed as digits or as a word; number words elsewhere
    # are no source.
    user_words = spelled_out(_user_words(seen))
    sources = _source_values(seen) + _source_values(user_words)
    said = _TIME_WINDOW.sub(" ", _without_seen_dates(_DATE_OR_TIME.sub(" ", reply), seen))
    tokens = [(t, vs) for t, vs in readings(said) if not all(v <= _SMALL_INT and v == int(v) for v in vs)]
    unplaced = [(t, vs) for t, vs in tokens if not any(_matches(t, v, sources) for v in vs)]
    if not unplaced:
        return []
    placed = [v for t, vs in tokens if (t, vs) not in unplaced for v in vs]
    computed = _derived([v for _, vs in readings(user_words) for v in vs] + placed)
    return [t for t, vs in unplaced if not any(_matches(t, v, computed) for v in vs)]


def _without_seen_dates(reply: str, seen: str) -> str:
    """The reply without the days it gives in figures that the model saw as a date."""
    days = {(int(day), int(month)) for month, day in _ISO_DATE.findall(seen)}

    def cut(date: re.Match[str]) -> str:
        return " " if (int(date["day"]), int(date["month"])) in days else date[0]

    return _SHORT_DATE.sub(cut, reply)


def readings(text: str) -> list[tuple[str, list[float]]]:
    """Each number in the text with the values it can mean ("1.500": 1.5 and 1500)."""
    found = []
    for token in _NUMBER.findall(_LIST_MARKER.sub(" ", text)):
        parts = re.split(r"[.,]", token)
        values = {float("".join(parts))} if len(parts) > 2 else set()
        if len(parts) == 2:
            values.add(float(f"{parts[0]}.{parts[1]}"))
            if len(parts[1]) == 3:
                values.add(float(parts[0] + parts[1]))
        if len(parts) == 1:
            values.add(float(token))
        found.append((token, sorted(values)))
    return found


def _source_values(text: str) -> list[float]:
    """Every value the model saw, also as kilo/milli, as a percent of 255 (brightness) and of 1 (volume)."""
    values = [v for _, vs in readings(_ISO_SEPARATOR.sub(" ", text)) for v in vs]
    return values + [v / 1000 for v in values] + [v * 1000 for v in values] + [v / 2.55 for v in values] + [
        v * 100 for v in values if v <= 1]


def _matches(token: str, value: float, sources: list[float]) -> bool:
    """Equal to a source value as said: rounded to the token's own decimals, or to a whole number."""
    decimals = len(re.split(r"[.,]", token)[-1]) if re.search(r"[.,]\d{1,2}$", token) else 0
    tolerance = 0.5 * 10 ** -decimals + 1e-9
    return any(abs(value - s) <= tolerance for s in sources)


def _derived(operands: list[float]) -> list[float]:
    """Every value one step of arithmetic, a percent as a fraction or a unit conversion makes from the operands."""
    values = []
    for a in operands:
        values += [a / 100, a * 100]
        values += [a * f for f in _CONVERSIONS] + [a / f for f in _CONVERSIONS] + [(a - 32) / 1.8, a * 1.8 + 32]
        for b in operands:
            values += [a + b, a - b, a * b, a * b / 100] + ([a / b, a / b * 100] if b else [])
    return values


def _user_words(seen: str) -> str:
    users = [m for m in json.loads(seen) if m.get("role") == "user"]
    content = users[-1].get("content") if users else ""
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
