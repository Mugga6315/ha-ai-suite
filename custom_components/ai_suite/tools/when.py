"""Times as the model gives them and as the tools write them, for History and Calendar."""

from collections.abc import Mapping
from datetime import datetime, timedelta
import re
from typing import Any, overload

from homeassistant.util import dt as dt_util

BARE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Indexed by date.weekday(); strftime's %A would follow the process locale.
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Models get the date maths wrong, even with today's date at hand, so the day is worked out here. English keywords
# only: the model translates the user's word for the day fine.
NAMED_DAYS = {"yesterday": -1, "today": 0, "tomorrow": 1}


@overload
def parse_when(value: str | None, default: datetime, anchor: datetime | None = None) -> datetime: ...


@overload
def parse_when(value: str | None, default: None, anchor: datetime | None = None) -> datetime | None: ...


def parse_when(value: str | None, default: datetime | None, anchor: datetime | None = None) -> datetime | None:
    """Parse an ISO timestamp, a named day (NAMED_DAYS), or a relative offset like '5d', '12h', '30m'.

    Relative offsets count back from `anchor` (the end of the range) when given, not from now.
    """
    if not value:
        return default
    text = value.strip()
    if (named := _named_day(text)) is not None:
        return named
    if (delta := parse_offset(text.removeprefix("-"))) is not None:  # "-7d" is 7 days back too
        return (anchor or dt_util.now()) - delta
    parsed = dt_util.parse_datetime(text)
    if parsed is None:
        parsed = dt_util.parse_datetime(f"{text}T00:00:00")
    if parsed is None:
        raise ValueError(
            f"Could not read the time '{value}'. Use an ISO timestamp "
            "(2030-01-15 or 2030-01-15T14:00:00) or an offset like 5d, 12h, 30m."
        )
    return dt_util.as_local(parsed) if parsed.tzinfo is None else parsed


def parse_offset(value: str) -> timedelta | None:
    """A length like '30m', '12h', '5d', '2w' or '1y'; None for anything else."""
    text = value.strip()
    if not text or text[-1] not in "mhdwy" or not text[:-1].replace(".", "", 1).isdigit():
        return None
    amount = float(text[:-1])
    return {
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
        "d": timedelta(days=amount),
        "w": timedelta(weeks=amount),
        "y": timedelta(days=amount * 365),
    }[text[-1]]


def names_a_day(value: str) -> bool:
    """Whether a time as the model gave it means a whole day: a bare date or a named day."""
    return bool(BARE_DATE.match(value)) or value.lower() in NAMED_DAYS


def counts_back(value: str) -> bool:
    """Whether a time as the model gave it is a length back from now: 7d, or -7d."""
    return parse_offset(value.strip().removeprefix("-")) is not None


def fmt_length(length: timedelta) -> str:
    """A length of time: "2 d 1 h 5 min", "1 h 5 min 3 s", "45 s"; from a day on without its seconds."""
    days, hours, minutes, seconds = _split(length)
    parts = [(days, "d"), (hours, "h"), (minutes, "min"), (0 if days else seconds, "s")]
    return " ".join(f"{amount} {unit}" for amount, unit in parts if amount) or "0 s"


def in_words(length: timedelta) -> str:
    """A length to be spoken: "2 hours 30 minutes", "1 minute", "40 seconds"."""
    parts = zip(_split(length), ("day", "hour", "minute", "second"), strict=True)
    return " ".join(f"{count} {unit}{'' if count == 1 else 's'}" for count, unit in parts if count) or "0 seconds"


def _split(length: timedelta) -> tuple[int, int, int, int]:
    """Days, hours, minutes and seconds."""
    minutes, seconds = divmod(max(0, round(length.total_seconds())), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    return days, hours, minutes, seconds


def _named_day(value: str) -> datetime | None:
    """The start of the local calendar day a name in NAMED_DAYS means."""
    days = NAMED_DAYS.get(value.strip().lower())
    if days is None:
        return None
    return dt_util.start_of_local_day(dt_util.now() + timedelta(days=days))


def asked_range(args: Mapping[str, Any], calendar_day: bool = False) -> tuple[datetime, datetime]:
    """The asked window; a ValueError names what is wrong with it."""
    raw_start = (args.get("start") or "").strip()
    # Consumption: a bare date without end is that calendar day, else yesterday's figure would reach into today.
    # History: a range from a past day runs up to now, else the model walks back one day per call.
    if calendar_day and names_a_day(raw_start) and not args.get("end"):
        start = parse_when(raw_start, dt_util.now())
        end = min(start + timedelta(days=1), dt_util.now())
    else:
        end = _end_of(args.get("end"))
        start = parse_when(args.get("start"), end - timedelta(days=1), anchor=end)
    if start >= end:
        raise ValueError(f"'start' ({start}) must be before 'end' ({end}).")
    return start, end


def _end_of(value: str | None) -> datetime:
    """The range's end, at most now; an end that names a day (a bare date or a named day) includes that day."""
    raw = (value or "").strip()
    end = parse_when(raw, dt_util.now())
    if names_a_day(raw):
        end += timedelta(days=1)
    return min(end, dt_util.now())


def range_text(start: datetime, end: datetime) -> str:
    """Echo the resolved window with weekday names, so a day the model got wrong shows in the answer."""
    return f"{moment_text(start)} -> {moment_text(end)}"


def day_text(when: datetime) -> str:
    """A day with its weekday: "2030-01-14 (Mon)"."""
    return f"{when:%Y-%m-%d} ({WEEKDAYS[when.weekday()][:3]})"


def moment_text(when: datetime | float, *, seconds: bool = False) -> str:
    """A time in the home's local time with its weekday; a statistics row gives a timestamp."""
    local = dt_util.as_local(when if isinstance(when, datetime) else dt_util.utc_from_timestamp(when))
    return f"{local:{'%Y-%m-%d %H:%M:%S' if seconds else '%Y-%m-%d %H:%M'}} ({WEEKDAYS[local.weekday()][:3]})"


def cut_label(label: str, start: datetime | None, end: datetime | None) -> str:
    """A period's label with the time it is cut at its `start` or `end`; None where it is whole."""
    edges = [f"from {moment_text(start)}"] if start else []
    edges += [f"until {moment_text(end)}"] if end else []
    return f"{label} ({', '.join(edges)})" if edges else label
