"""Texts others wrote (rules, notes) shown in repair issues: the user sees every character of what he decides on."""

import re

_PUNCTUATION = re.compile(r"([!-/:-@\[-`{-~])")


def visible(text: str) -> str:
    """The text with its invisible characters (zero width, direction marks) named, for a plain label."""
    return "".join(char if char.isprintable() else f"[U+{ord(char):04X}]" for char in text)


def literal(text: str) -> str:
    """The same for a description, which Home Assistant renders as Markdown: that would drop an HTML comment or a link."""
    return _PUNCTUATION.sub(r"\\\1", visible(text))
