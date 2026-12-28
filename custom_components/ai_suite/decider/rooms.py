"""Whether a request names a room, by its words."""

from collections.abc import Iterable, Mapping
import re

from ..languages import LANGUAGES, pattern

# Matched anywhere in a word, so compounds count. A match where no room is meant ("Hallo" holds "hall") only keeps a
# hand-off; a room word missing here lets a doubted room pass as none.
_ROOM_WORDS = pattern(lambda language: language.rooms.words)

_SEVERAL = pattern(lambda language: language.rooms.several)
# A home without an area of its own for one of these may hold it in the area of another.
_ONE_OUTSIDE = frozenset({"garden", "terrace"})


def names_a_room(text: str, areas: Mapping[str, list[str]], language: str | None = None) -> bool:
    """Whether `text` holds a room or floor word, or one of the home's area names or aliases.

    `language`: the code of the only language whose room words count; None: every language's.
    """
    lowered = text.casefold()
    own_names = (name.casefold() for area, aliases in areas.items() for name in (area, *aliases))
    if language in LANGUAGES:
        named = re.search(LANGUAGES[language].rooms.words, text, re.IGNORECASE)
    else:
        named = _ROOM_WORDS.search(text)
    return named is not None or any(name in lowered for name in own_names)


def without_rooms(text: str, areas: Mapping[str, list[str]]) -> str:
    """The text without the words that name a room and the home's own names for its areas."""
    for name in sorted({name for area, aliases in areas.items() for name in (area, *aliases) if name}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", " ", text, flags=re.IGNORECASE)
    return " ".join(word for word in text.split() if not _ROOM_WORDS.search(word))


def is_a_room(name: str, areas: Mapping[str, list[str]]) -> bool:
    """Whether the name is only a room's: a word for a kind of room, or an area's name that holds a room word."""
    if any(re.fullmatch(words, name, re.IGNORECASE) for language in LANGUAGES.values()
           for words in language.rooms.kinds.values()):
        return True
    own_names = {own.casefold() for area, aliases in areas.items() for own in (area, *aliases)}
    return name.casefold() in own_names and _ROOM_WORDS.search(name) is not None


def names_another_room(text: str, room: str, areas: Mapping[str, list[str]], language: str | None) -> bool:
    """Whether `text` clearly names a room other than the area `room`: any doubt is no.

    `language`: the code of the request's language; its room words count only in it, None: no room word counts.
    """
    own_names = (room, *areas.get(room, ()))
    if any(re.search(rf"\b{re.escape(name)}", text, re.IGNORECASE) for name in own_names):
        return False
    own = kinds_of_room(own_names)
    if language in LANGUAGES and own & (_said_kinds(text, language) | _part_kinds(text, language)):
        return False
    others = [name for area, aliases in areas.items() if area != room for name in (area, *aliases)]
    if any(_says_area(name, text, language) for name in others):
        return True
    said = _said_kinds(text, language) if language in LANGUAGES else set()
    if said & kinds_of_room(others):
        return True
    if not said or not own or any(_SEVERAL.search(name) for name in own_names):
        return False
    return not (said <= _ONE_OUTSIDE and own & _ONE_OUTSIDE)


def _says_area(name: str, text: str, language: str | None) -> bool:
    """Whether the text says the area's name; a room word of another language than the text's only with a capital."""
    said = re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE)
    if said is None:
        return False
    foreign = language in LANGUAGES and not _said_kinds(name, language) and bool(kinds_of_room([name]))
    return not foreign or said.group()[0].isupper()


def kinds_of_room(names: Iterable[str]) -> set[str]:
    """The kinds of room the names stand for, in any language, a combined area's all."""
    text = " / ".join(names)
    return {kind for code in LANGUAGES for kind in _said_kinds(text, code) | _part_kinds(text, code)}


def _said_kinds(text: str, language: str) -> set[str]:
    return _found(LANGUAGES[language].rooms.kinds, text)


def _part_kinds(text: str, language: str) -> set[str]:
    return _found(LANGUAGES[language].rooms.kind_parts, text)


def _found(words_by_kind: Mapping[str, str], text: str) -> set[str]:
    return {kind for kind, words in words_by_kind.items() if re.search(words, text, re.IGNORECASE)}
