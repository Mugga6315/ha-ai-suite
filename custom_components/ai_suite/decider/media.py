"""What to play: the name and the artist from the request, the kind of media from the decider.

Music Assistant finds the item by name (music_assistant.play_media), as its own LLM blueprint has it filled
(music-assistant/voice-support, llm_voice_script.yaml).
"""

from collections.abc import Iterable
from dataclasses import dataclass
import re

from ..languages import LANGUAGES, alternatives, merged, pattern
from .decision import words
from .directions import says_on_or_off
from .orders import opens_with_a_verb, without_asking
from .turn import HandOff

# Music Assistant's media types that a voice request names (its play_media `media_type`).
MEDIA_TYPES = {
    "artist": "an artist or a band",
    "track": "a song",
    "album": "an album",
    "playlist": "a playlist",
    "radio": "a radio station",
}

_POLITE = re.compile(rf"\b{alternatives(lambda language: language.polite)}\b", re.IGNORECASE)
_PLAY_NOT = pattern(lambda language: language.media.play_not)
_PLAY = re.compile(rf"^{alternatives(lambda language: language.media.play)}\s+", re.IGNORECASE)
_PLAY_END = re.compile(rf"\s+{alternatives(lambda language: language.media.play_end)}$", re.IGNORECASE)
_PLAY_LAST = re.compile(rf"\s+{alternatives(lambda language: language.media.play_last)}$", re.IGNORECASE)
_FILLER = re.compile(rf"^(?:{alternatives(lambda language: language.media.filler)}\s+)+", re.IGNORECASE)
_KIND = re.compile(
    rf"\b{alternatives(lambda language: language.media.kind_articles)}?\s*"
    rf"{alternatives(lambda language: language.media.kinds)}\b",
    re.IGNORECASE,
)
_ARTICLE = re.compile(rf"^{alternatives(lambda language: language.media.kind_articles)}\s+", re.IGNORECASE)
_PUT_ON = [re.compile(rf"^{put_on}$", re.IGNORECASE) for language in LANGUAGES.values()
           if (put_on := language.media.put_on)]
_BY = re.compile(rf"\s+{alternatives(lambda language: language.media.by)}\s+", re.IGNORECASE)
_ROOM_WORDS = alternatives(lambda language: language.rooms.before_room)
# Words for music in general: before the word for "by", the artist is what to play.
_ANYTHING = merged(lambda language: language.media.anything)
# A place in the queue (next, previous, last), no name. Music Assistant finds a title with such a word in it, and
# some deciders send such skips down the play path.
_SKIP = re.compile(
    rf"^{alternatives(lambda language: language.media.skip_articles)}?\s*"
    rf"{alternatives(lambda language: language.media.queue)}"
    rf"(?:\s+{alternatives(lambda language: language.media.again)})?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Media:
    """What Music Assistant should find and play."""

    type: str | None  # None: the decider was unsure; `candidates` are its likeliest types, for a lookup by name
    name: str
    artist: str | None = None
    candidates: tuple[str, ...] = ()


# Music Assistant's search (music_assistant.search) answers per media type under these keys.
RESULT_KEY = {"artist": "artists", "album": "albums", "track": "tracks", "playlist": "playlists", "radio": "radio"}
# An unsure media type is looked up among the decider's likeliest types only: by name alone nearly every name is
# also a playlist, an album or a podcast somewhere.
LOOKUP_TYPES = 3


def type_found(name: str, candidates: Iterable[str], found: dict[str, list[dict]]) -> str | None:
    """The one candidate type with an item of exactly that name (case aside) in a search's answer.

    None for none or several.
    """
    wanted = name.casefold()
    named = [kind for kind in candidates
             if any((item.get("name") or "").casefold() == wanted for item in found.get(RESULT_KEY[kind], []))]
    return named[0] if len(named) == 1 else None


def forbids_playing(text: str) -> bool:
    """Whether the request is not to play something; a title may hold a negation too."""
    return _PLAY_NOT.search(text) is not None


# A word of a name counts inside a device's longer word from this length on.
_MIN_PART = 4


def named_in(text: str, rooms: Iterable[str], room_named: bool, devices: str = "") -> tuple[str, str | None]:
    """The name and the artist the request names, its room phrase left out; HandOff when no name is left.

    `room_named`: the decider heard a room, which the text may call by a word the home has no alias for. `devices`: the
    names of the home's devices, which a request may switch on in the same words.
    """
    rooms = list(rooms)
    request = re.sub(r"\s+", " ", _POLITE.sub("", text.strip(" .!?"))).strip()
    if not _PLAY.match(request):
        request = without_asking(request)
    if _PLAY.match(request):
        request = _PLAY.sub("", request)
        if (named := words(request)) and named <= words(devices):  # the device itself, switched on
            raise HandOff(f"a device to start, or a name to play: {text!r}")
    elif _PLAY_LAST.search(request):
        request = _PLAY_LAST.sub("", request)
    elif says_on_or_off(request):
        name = _put_on(request, rooms, room_named)
        if name is None or _shares_a_word(name, devices):  # a decider may take a player's name for one to play
            raise HandOff(f"a device to switch on or off, or a name to play: {text!r}")
        request = name
    elif opens_with_a_verb(request) or _names_a_device(_without_room(request, rooms, room_named), devices):
        # A verb or a player's name is no part of a title.
        raise HandOff(f"the words do not say which part is the name to play: {text!r}")
    rest = _FILLER.sub("", _PLAY_END.sub("", request))
    rest = re.sub(r"\s+", " ", _KIND.sub("", _without_room(rest, rooms, room_named))).strip()
    parts = _BY.split(rest, maxsplit=1)
    name = parts[0]
    artist = re.sub(r"^the\s+", "", parts[1], flags=re.IGNORECASE) if len(parts) > 1 else None
    if artist and name.lower() in _ANYTHING:
        name, artist = artist, None
    if not name or _ARTICLE.sub("", name.lower()) in _ANYTHING:  # music in general: no item to find
        raise HandOff(f"nothing to play named in {text!r}")
    if _SKIP.match(name):
        raise HandOff(f"a skip, not a name to play: {text!r}")
    return name, artist


def _put_on(request: str, rooms: list[str], room_named: bool) -> str | None:
    """What a request to switch something on names, its room aside; None for any other request."""
    # The room may stand behind the particle.
    for asked in (request, _without_room(request, rooms, room_named)):
        for put_on in _PUT_ON:
            if match := put_on.match(asked):
                return _without_room(match["name"], rooms, room_named)
    return None


def _names_a_device(text: str, devices: str) -> bool:
    """Whether a word of the text is one of a device's name; a station's own name may hold "radio"."""
    return _shares_a_word(" ".join(words(text) - _ANYTHING), devices)


def _shares_a_word(name: str, devices: str) -> bool:
    """Whether a word of the name is one of the devices' names or inside one, numbers aside."""
    known = devices.casefold()
    return any(word in words(devices) or (len(word) >= _MIN_PART and word in known)
               for word in words(name) if not word.isdigit())


def kind_question(name: str, artist: str | None) -> tuple[str, dict]:
    """What the decider is told the user wants to play, and the question what kind of media that is."""
    wanted = f'The user wants to play "{name}"' + (f" by {artist}" if artist else "")
    return wanted, {"type": "choice", "instructions": f'What is "{name}"?', "criteria": MEDIA_TYPES}


def _without_room(text: str, rooms: Iterable[str], room_named: bool) -> str:
    """The text without its room phrase: a home's room name, else, when a room was heard, "in <word>" at an end."""
    if names := sorted({room for room in rooms if room}, key=len, reverse=True):
        known = "|".join(re.escape(name) for name in names)
        cut = re.sub(rf"(?:^|\s+){_ROOM_WORDS}\s+(?:{known})\b", "", text, flags=re.IGNORECASE)
        if cut != text:
            return cut
    if not room_named:
        return text
    # The end first: a title may begin like a room phrase.
    closing = re.sub(rf"\s+{_ROOM_WORDS}\s+\w+$", "", text, flags=re.IGNORECASE)
    return closing if closing != text else re.sub(rf"^{_ROOM_WORDS}\s+\w+\s+", "", text, flags=re.IGNORECASE)
