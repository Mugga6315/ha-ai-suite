"""The text model's streamed answer as HA chat-log deltas: reply and reasoning as they arrive, tool calls once whole.

HA's chat log speaks the reply while it arrives.
"""

from collections.abc import AsyncGenerator, AsyncIterable
from dataclasses import dataclass
import json
import re

import demoji
from openai.types.chat import ChatCompletionChunk

from homeassistant.components import conversation
from homeassistant.helpers import llm
from homeassistant.util.ulid import ulid_now

from ..monitor import recorder

THINK_OPEN, THINK_CLOSE = "<think>", "</think>"

# Markdown's emphasis and code marks around words on one line: a run of the mark that no space follows, up to the same
# run that no space precedes and no word follows. A single star around figures alone may be meant (a phone code).
_MARKED = re.compile(r"(\*{2,3})(?![\s*])([^*\n]*[^\s*])\1(?![\w*])"
                     r"|(\*)(?![\s*])(?=[^*\n]*[^\W\d_])([^*\n]*[^\s*])\3(?![\w*])"
                     r"|(`+)(?![\s`])([^`\n]*[^\s`])\5(?![\w`])")
_MARKS = re.compile(r"\*+|`+")


async def deltas(
    stream: AsyncIterable[ChatCompletionChunk], strip_emojis: bool, strip_marks: bool
) -> AsyncGenerator[conversation.AssistantContentDeltaDict | conversation.ToolResultContentDeltaDict]:
    """The stream's chunks as one assistant message, then an error result per tool call whose arguments are no JSON.

    `strip_marks`: Markdown's emphasis and code marks are left out: a voice reads them, an app may show them raw.
    """
    text, calls = _ReplyText(strip_marks), _ToolCalls()
    started = False
    async for chunk in stream:
        if chunk.usage is not None:
            recorder.stream_usage(chunk.usage)
        if not chunk.choices:  # the usage chunk
            continue
        if finish := chunk.choices[0].finish_reason:
            recorder.stream_finish(finish)
        delta = chunk.choices[0].delta
        out: conversation.AssistantContentDeltaDict = {}
        if not started:
            out["role"] = "assistant"
            started = True
        # vLLM names the field `reasoning`, llama.cpp `reasoning_content`.
        thinking = getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None) or ""
        if thinking or delta.content or delta.tool_calls:
            recorder.stream_token()
        reply = ""
        if delta.content:
            content = delta.content
            if strip_emojis:
                # demoji loads its table on import; replace is a regex, nothing to move off the event loop.
                content = demoji.replace(content, "")
            tagged, reply = text.add(content)
            thinking += tagged
        _set(out, thinking, reply)
        for piece in delta.tool_calls or ():
            calls.add(piece)
        if out:
            yield out
    recorder.stream_end()
    if not started:
        return
    last: conversation.AssistantContentDeltaDict = _set({}, *text.flush())
    if tool_calls := calls.inputs():
        last["tool_calls"] = tool_calls
    if last:
        yield last
    for call in tool_calls:
        if call.external:
            yield _argument_error(call)


def _set(
    out: conversation.AssistantContentDeltaDict, thinking: str, reply: str
) -> conversation.AssistantContentDeltaDict:
    if thinking:
        out["thinking_content"] = thinking
    if reply:
        out["content"] = reply
    return out


class _ReplyText:
    """Splits the model's text into reasoning (between think tags) and the reply, without its leading blank space."""

    def __init__(self, strip_marks: bool) -> None:
        self._in_think = False
        self._reply_started = False
        self._held = ""  # a tag that may be cut by the chunk border
        self._marks = _MarkedText() if strip_marks else None

    def add(self, text: str) -> tuple[str, str]:
        """The reasoning and the reply in this piece of text."""
        text, self._held = self._held + text, ""
        thinking: list[str] = []
        reply: list[str] = []
        while text:
            tag = THINK_CLOSE if self._in_think else THINK_OPEN
            before, found, text = text.partition(tag)
            if not found:
                cut = len(before) - _partial_tag_length(before, tag)
                before, self._held = before[:cut], before[cut:]
            (thinking if self._in_think else reply).append(before)
            if found:
                self._in_think = not self._in_think
        return "".join(thinking), self._visible("".join(reply))

    def flush(self) -> tuple[str, str]:
        """What was held back at the end of the stream: it was no tag."""
        held, self._held = self._held, ""
        reply = self._visible("" if self._in_think else held)
        if self._marks:
            reply += self._marks.flush()
        return (held if self._in_think else "", reply)

    def _visible(self, reply: str) -> str:
        if self._marks:
            reply = self._marks.add(reply)
        if not self._reply_started:
            # A voice reads what it gets, and models often open with line breaks.
            reply = reply.lstrip()
            self._reply_started = bool(reply)
        return reply


class _MarkedText:
    """Leaves Markdown's emphasis and code marks out of a text that comes in pieces."""

    def __init__(self) -> None:
        self._held = ""  # from a mark whose other end has not come yet
        self._before = ""  # the character before the held text

    def add(self, text: str) -> str:
        """The text that is sure by now, without its marks."""
        self._held += text
        return self._sure(ended=False)

    def flush(self) -> str:
        """What was held back at the end of the text."""
        return self._sure(ended=True)

    def _sure(self, *, ended: bool) -> str:
        sure = []
        while mark := _MARKS.search(self._held):
            sure.append(self._taken(mark.start()))
            line_ended = ended or "\n" in self._held
            marked = None if self._before.isalnum() else _MARKED.match(self._held)
            if marked and (line_ended or marked.end() < len(self._held)):  # else a word may follow the closing mark
                inner = next(group for group in marked.group(2, 4, 6) if group is not None)
                self._taken(marked.end())
                self._before = inner[-1]
                sure.append(inner)
            elif line_ended or self._opens_nothing():
                sure.append(self._taken(mark.end() - mark.start()))
            else:
                return "".join(sure)
        sure.append(self._taken(len(self._held)))
        return "".join(sure)

    def _opens_nothing(self) -> bool:
        """Whether the mark at the start of the held text cannot open: a space follows it or a word goes before it."""
        after = self._held.lstrip(self._held[0])
        return bool(after) and (after[0].isspace() or self._before.isalnum())

    def _taken(self, length: int) -> str:
        text, self._held = self._held[:length], self._held[length:]
        self._before = text[-1:] or self._before
        return text


def _partial_tag_length(text: str, tag: str) -> int:
    """How many characters at the end of text begin the tag ("<thi" of "<think>")."""
    for length in range(min(len(tag) - 1, len(text)), 0, -1):
        if tag.startswith(text[-length:]):
            return length
    return 0


class _ToolCalls:
    """Tool calls streamed in pieces: a piece with a new id or a new tool name starts a call, any other continues the last.

    Not by index or id alone: llama.cpp sends the id with the first piece only, Ollama gives parallel calls one index,
    some OpenRouter engines repeat one id across parallel calls.
    """

    def __init__(self) -> None:
        self._calls: list[_Call] = []

    def add(self, piece) -> None:
        function = piece.function
        name = function.name if function else None
        last = self._calls[-1] if self._calls else None
        if last is None or (piece.id and piece.id != last.id) or (name and name != last.name):
            last = _Call(piece.id, name)
            self._calls.append(last)
        last.arguments += (function.arguments if function else None) or ""

    def inputs(self) -> list[llm.ToolInput]:
        """The calls for HA. A call whose arguments are no JSON is marked external, so HA does not run it."""
        used: set[str] = set()
        inputs = []
        for call in self._calls:
            # HA tracks a call by its id, so a repeated or missing one is replaced.
            call_id = call.id if call.id and call.id not in used else ulid_now()
            used.add(call_id)
            raw = call.arguments or "{}"
            try:
                inputs.append(llm.ToolInput(id=call_id, tool_name=call.name or "", tool_args=json.loads(raw)))
            except json.JSONDecodeError:
                inputs.append(llm.ToolInput(id=call_id, tool_name=call.name or "", tool_args={"invalid_json": raw},
                                            external=True))
        return inputs


@dataclass
class _Call:
    id: str | None
    name: str | None
    arguments: str = ""


def _argument_error(call: llm.ToolInput) -> conversation.ToolResultContentDeltaDict:
    arguments = call.tool_args["invalid_json"]
    message = f"The call was not run: its arguments are no valid JSON ({arguments}). Call the tool again with valid JSON."
    return {
        "role": "tool_result", "tool_call_id": call.id, "tool_name": call.tool_name,
        "result": llm.ToolResult(data={"error": message}, error=True),
    }
