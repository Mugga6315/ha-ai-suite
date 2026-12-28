"""What the user hears of a reply while the model still writes it: its sentences, once the reply check passed them."""

from collections.abc import Callable
import re
from types import TracebackType
from typing import Any, Self

from homeassistant.components import conversation

_SENTENCE_END = re.compile(r"[.!?…:](?=\s)|\n")
# Home Assistant speaks a reply from its 60th character on, or from its end: a shorter part told earlier gains nothing,
# and could not be taken back (assist_pipeline/default_pipeline.py, STREAM_RESPONSE_CHARS).
_WORTH_TELLING = 60


class CheckedSpeech:
    """Stands in for the chat log's listener in a turn: tells it everything at once, a reply's text sentence by sentence.

    `passes`: whether the reply up to a sentence's end may be heard. A part it refuses waits for the whole reply's check:
    a value that a later sentence explains looks made up until then.
    """

    def __init__(self, chat_log: conversation.ChatLog, passes: Callable[[str], bool]) -> None:
        """Listen to `chat_log` between __enter__ and __exit__."""
        self._chat_log = chat_log
        self._passes = passes
        self._listener = chat_log.delta_listener
        self._reply = ""  # the text of the message being written
        self._told = 0  # how many of its characters the listener knows
        self._checked = 0  # up to where it was checked, told or not

    def __enter__(self) -> Self:
        """Take the listener's place, if the log has one."""
        if self._listener is not None:
            self._chat_log.delta_listener = self._on_delta
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        """Give the listener its place back; text not told by now is never heard."""
        self._chat_log.delta_listener = self._listener

    @property
    def heard(self) -> str:
        """What the listener was told of the newest message."""
        return self._reply[: self._told]

    def tell_rest(self) -> None:
        """Tell the listener what is left of the newest message."""
        self._tell(len(self._reply))

    def _on_delta(self, _chat_log: conversation.ChatLog, delta: dict[str, Any]) -> None:
        if delta.get("role", "assistant") != "assistant":
            self._pass_on(delta)
            return
        if "role" in delta:  # a new message
            self._reply, self._told, self._checked = "", 0, 0
            self._pass_on({"role": delta["role"]})
        self._reply += delta.get("content") or ""
        if delta.get("tool_calls"):  # what a model says before it calls a tool is no reply, and is not checked
            self.tell_rest()
        self._pass_on({key: value for key, value in delta.items() if key not in ("role", "content")})
        self._tell_passed_sentences()

    def _tell_passed_sentences(self) -> None:
        end = max((found.end() for found in _SENTENCE_END.finditer(self._reply, self._checked)), default=0)
        if end <= max(self._checked, _WORTH_TELLING):
            return
        self._checked = end
        if self._passes(self._reply[:end]):
            self._tell(end)

    def _tell(self, end: int) -> None:
        text, self._told = self._reply[self._told : end], end
        self._pass_on({"content": text} if text else {})

    def _pass_on(self, delta: dict[str, Any]) -> None:
        if delta and self._listener is not None:
            self._listener(self._chat_log, delta)
