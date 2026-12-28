"""failures.md: tool calls that failed and what the review found, one line each; written and read only here."""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import re

from homeassistant.core import HomeAssistant
from homeassistant.util.file import write_utf8_file_atomic

from .const import LOGGER
from .note_text import bullets_of, make_frontmatter, read_or_empty

FAILURES_FILE = "failures.md"
# Opens the source of a review's note, before its findings; an earlier version's reviews had another.
_REVIEW_TAG, _OLD_REVIEW_TAG = "review:", "analyzer:"
# The file is never pruned, it is the debugging record. The marker keeps handled notes out of the nightly prompt.
_ACK_MARKER = "[ack "
_NOTE = re.compile(r"(?P<day>\d{4}-\d{2}-\d{2}) [\d:]+ (?P<source>\S+): (?P<text>.*)")
_ACK = re.compile(r"(?P<note>.*?) \[ack (?P<day>\d{4}-\d{2}-\d{2}): (?P<why>.*)\]")
# The request a review's note quotes, before its finding.
_QUOTED_REQUEST = re.compile(rf'^(- \S+ \S+ {_REVIEW_TAG}[^"]*: )".*?" - ')


@dataclass(frozen=True, slots=True)
class Note:
    """One line of failures.md in its parts; a line of another shape is all text."""

    line: str  # without its bullet
    text: str
    day: str | None = None
    tool: str | None = None  # the one that failed; None for a review's note
    findings: tuple[str, ...] = ()  # of a review
    outdated: bool = False  # written by an earlier version's review


@dataclass(frozen=True, slots=True)
class Handled:
    """A note that was marked as handled, on which day and why."""

    note: Note
    day: str
    why: str


def note_of(line: str) -> Note:
    """The note a line holds, its bullet left out."""
    if (found := _NOTE.fullmatch(line)) is None:
        return Note(line, line)
    source = found["source"]
    if source.startswith(_REVIEW_TAG):
        return Note(line, found["text"], found["day"], findings=tuple(source.removeprefix(_REVIEW_TAG).split(",")))
    if source.startswith(_OLD_REVIEW_TAG):
        return Note(line, found["text"], found["day"], outdated=True)
    return Note(line, found["text"], found["day"], tool=source)


def notes_of(failures: str) -> list[Note]:
    """The notes of failures.md."""
    return [note_of(line) for line in bullets_of(failures)]


def handled_notes(lines: list[str]) -> Iterator[Handled]:
    """The notes among the lines that are marked as handled."""
    for line in lines:
        if found := _ACK.fullmatch(line):
            yield Handled(note_of(found["note"]), found["day"], found["why"])


class FailureLog:
    """The file, with a lock of its own: voice turns write it and must not wait for a nightly job's store lock."""

    def __init__(self, hass: HomeAssistant, root: Path) -> None:
        """The file in the store at `root`."""
        self._hass = hass
        self._path = root / FAILURES_FILE
        self._lock = asyncio.Lock()

    async def async_record(self, tool: str, detail: str) -> None:
        """Note a tool call that could not be answered."""
        try:
            async with self._lock:
                await self._hass.async_add_executor_job(self._append, tool, detail)
        except OSError:  # never let bookkeeping break a tool's own error path
            LOGGER.exception("could not record failure for %s", tool)

    async def async_record_review(self, findings: str, request: str, detail: str) -> None:
        """Note what a review found in the turn with this request."""
        await self.async_record(f"{_REVIEW_TAG}{findings}", f'"{request}" - {detail}')

    async def async_read(self, only_open: bool = True) -> str:
        """failures.md as text; `only_open`: without the notes marked as handled, so no mistake is learned from twice."""
        text = await self._hass.async_add_executor_job(read_or_empty, self._path)
        if not only_open:
            return text
        return "".join(line for line in text.splitlines(keepends=True) if not _is_handled(line))

    async def async_acknowledge(self, containing: str, why: str) -> int:
        """Mark the open notes that hold `containing` as handled, how many; a marked note loses the request it quotes."""
        def _mark() -> int:
            stamp = datetime.now(UTC).strftime("%Y-%m-%d")
            mark = f"{_ACK_MARKER}{stamp}: {' '.join(why.split()) or 'handled'}]"
            lines, marked = [], 0
            for line in read_or_empty(self._path).splitlines(keepends=True):
                if line.startswith("- ") and not _is_handled(line) and containing.lower() in line.lower():
                    lines.append(f"{_without_request(line).rstrip()} {mark}\n")
                    marked += 1
                else:
                    lines.append(line)
            if marked:
                self._path.write_text("".join(lines), encoding="utf-8")
            return marked

        async with self._lock:
            return await self._hass.async_add_executor_job(_mark)

    async def async_forget_requests(self, before: str, waiting: set[str]) -> None:
        """Take the quoted requests out of the notes that are handled or older than the day `before`.

        `waiting`: the notes, as Note.line, behind a suggestion the user has not answered; they stay whole.
        """
        def _forget() -> None:
            text = read_or_empty(self._path)
            kept = "".join(
                _without_request(line)
                if (_ACK_MARKER in line or line[2:12] < before) and line[2:].rstrip() not in waiting else line
                for line in text.splitlines(keepends=True)
            )
            if kept != text:
                write_utf8_file_atomic(str(self._path), kept)

        async with self._lock:
            await self._hass.async_add_executor_job(_forget)

    def _append(self, source: str, detail: str) -> None:
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        if not self._path.exists():
            load_when = "the user asks why an answer failed, or what the assistant has been getting wrong"
            self._path.write_text(make_frontmatter("failures", ["failures"], load_when=load_when), encoding="utf-8")
        with self._path.open("a", encoding="utf-8") as file:
            file.write(f"- {stamp} {source}: {' '.join(detail.split())}\n")


def _is_handled(line: str) -> bool:
    return line.startswith("- ") and _ACK_MARKER in line


def _without_request(line: str) -> str:
    """A line of the file without the words of the request it quotes."""
    return _QUOTED_REQUEST.sub(r"\1", line)
