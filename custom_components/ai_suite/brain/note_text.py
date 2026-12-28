"""The text of the store's markdown files: frontmatter, bullets, and what of a file fits into a prompt."""

from datetime import UTC, datetime
from pathlib import Path
import re

_LINE_CRUFT = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\d{4}-\d{2}-\d{2}[T ][\d:.]+(?:[+-]\d{2}:\d{2}|Z)?\s+)?"
)


def read_or_empty(path: Path) -> str:
    """The file's text; empty while there is no such file."""
    return path.read_text(encoding="utf-8") if path.exists() else ""


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse YAML-like frontmatter from markdown text."""
    body = text
    front = {}
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            raw = text[4:end]
            body = text[end + 5 :]
            for line in raw.splitlines():
                m = re.match(r"(\w+):\s*(.+)", line)
                if m:
                    front[m.group(1)] = m.group(2).strip()
    return front, body


def make_frontmatter(title: str, tags: list[str], load_when: str = "") -> str:
    """The frontmatter of a new file; `load_when`: when a reader needs it, for the index."""
    lines = ["---"]
    lines.append(f"title: {title}")
    # A YAML list, not a bare string: `tags: a, b` is ONE tag containing a comma
    # and a space, an invalid tag name. `[a, b]` is two tags.
    lines.append(f"tags: [{', '.join(tags)}]")
    if load_when:
        lines.append(f"load_when: {load_when}")
    lines.append(f"created: {datetime.now(UTC).isoformat()}")
    lines.append("---\n")
    return "\n".join(lines)


def body_of(text: str) -> str:
    """A note without its frontmatter: that is bookkeeping and would only cost prompt budget."""
    return parse_frontmatter(text)[1]


def bullets_of(text: str) -> list[str]:
    """The texts of a file's top-level bullets."""
    return [line[2:].strip() for line in text.splitlines() if line.startswith("- ")]


def clean_lines(text: str) -> list[str]:
    """Strip model-supplied bullets/timestamps; store adds its own format."""
    lines = [_LINE_CRUFT.sub("", line, count=1).strip() for line in text.splitlines()]
    return [line for line in lines if line]


def strip_bullet_prefix(text: str) -> str:
    """Drop a leading '- ' and timestamp."""
    return _LINE_CRUFT.sub("", text, count=1).strip()


def clip(text: str, limit: int, what: str) -> str:
    """Truncate to a char budget and say so."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[... {len(text) - limit} more chars of {what} not shown]"


def clip_rules(text: str, limit: int, what: str) -> str:
    """The same for a file of rules, whole ones only: the first half of a rule can say something else than the rule."""
    if len(text) <= limit:
        return text
    # A rule goes on in indented lines. One rule beyond the budget alone is cut all the same: better than none.
    ends = [found.start() for found in re.finditer(r"\n(?=\S)", text) if text[: found.start()].strip()]
    return clip(text, max((end for end in ends if end <= limit), default=limit), what)
