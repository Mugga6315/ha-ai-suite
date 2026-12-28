"""The languages AI Suite understands: one module each, all filled the same way (words.py).

A request is matched against every language at once, as people mix them. A new language is one module like de.py and
its entry in LANGUAGES. No HA imports.
"""

from collections.abc import Callable, Iterable
import re
import unicodedata

from . import de, en
from .words import Language

LANGUAGES: dict[str, Language] = {"de": de.LANGUAGE, "en": en.LANGUAGE}
LANGUAGE_NAMES = {code: language.name for code, language in LANGUAGES.items()}
# For a language without a module: its replies' sentences and decimal point.
FALLBACK = LANGUAGES["en"]


def alternatives(part: Callable[[Language], str]) -> str:
    """The part of every language as one group; a group that never matches when no language has the part."""
    found = [f"(?:{text})" for language in LANGUAGES.values() if (text := part(language))]
    return f"(?:{'|'.join(found)})" if found else "(?!)"


def pattern(part: Callable[[Language], str]) -> re.Pattern[str]:
    """The part of every language as one case-insensitive pattern."""
    return re.compile(alternatives(part), re.IGNORECASE)


def merged(part: Callable[[Language], Iterable[str]]) -> frozenset[str]:
    """The words of every language."""
    return frozenset(word for language in LANGUAGES.values() for word in part(language))


def language_of_tag(tag: str) -> Language:
    """The language of an HA language tag ("de-DE"); FALLBACK for one without a module."""
    return LANGUAGES.get(module_code(tag) or "", FALLBACK)


def module_code(tag: str | None) -> str | None:
    """The code of the module for an HA language tag ("de-DE": "de"); None for none or one without a module."""
    code = (tag or "").split("-", 1)[0].lower()
    return code if code in LANGUAGES else None


def language_said(text: str) -> str | None:
    """The code of the request's language as all its words tell it; None when one is unknown or of another language.

    With unknown words, which may be a title's, only those for on, off, open or close tell.
    """
    said = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", text)
    own = [word.casefold() for index, word in enumerate(said) if index == 0 or word[0].islower()]
    known = [{code for code, language in LANGUAGES.items() if _has_word(language, word)} for word in own]
    only = {code for codes in known if len(codes) == 1 for code in codes}
    if not all(known):
        directed = {code for code, language in LANGUAGES.items() if _says_a_direction(language, text)}
        only = directed if only <= directed else set()
    return only.pop() if len(only) == 1 else None


def _says_a_direction(language: Language, text: str) -> bool:
    said = language.directions
    return any(re.search(words, text, re.IGNORECASE) for words in (said.on, said.off, said.open, said.close))


def _has_word(language: Language, word: str) -> bool:
    if any(word in words for words in (
        language.stopwords, language.function_words, language.requests.follow_up, language.requests.bare,
        language.timers.filler, language.calendar.filler,
    )):
        return True
    return any(re.fullmatch(words, word, re.IGNORECASE) for words in (
        language.lights.generic, language.media.play, language.media.play_end, language.media.by,
        language.timers.minutes, language.timers.seconds, language.timers.hours, language.lists.add,
        language.lists.to_list,
    ))


def ascii_spelling(text: str) -> str:
    """Lowercase text in ASCII letters: every language's transliteration first, then accents dropped."""
    for language in LANGUAGES.values():
        for letter, spelling in language.transliteration.items():
            text = text.replace(letter, spelling)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
