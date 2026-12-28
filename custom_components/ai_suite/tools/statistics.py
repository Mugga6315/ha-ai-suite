"""The get_statistics tool: a sensor's values over time, from the long-term statistics of HA's recorder."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import logging
from statistics import mean
from typing import Any, Literal

import probatio
from sqlalchemy import func, select

from homeassistant.components import recorder
from homeassistant.components.recorder import statistics
from homeassistant.components.recorder.db_schema import Statistics, StatisticsShortTerm
from homeassistant.components.recorder.util import session_scope
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from .entity_lookup import (
    entities_meant,
    exists,
    listed,
    only_one,
    titled,
    unknown_entity,
)
from .spec import READ_ONLY, ToolArgs, ToolError, ToolSpec
from .when import asked_range, counts_back, cut_label, day_text, moment_text, range_text

_LOGGER = logging.getLogger(__name__)

# Beyond this many breakdown rows the question was about a coarser unit: coarsen rather than truncate.
MAX_BREAKDOWN_ROWS = 40

type Period = Literal["hour", "day", "week", "month"]

_BREAKDOWNS: tuple[Period, ...] = ("day", "week", "month")
_PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}
_COARSER: tuple[Period, ...] = ("hour", "day", "week", "month")
# HA counts the period a range ends in, also when it ends with that period's first moment.
_JUST_BEFORE = timedelta(milliseconds=1)


@dataclass(frozen=True, slots=True)
class Metadata:
    """What the recorder knows of a statistic: a counter or a measurement, its unit, and how far back its rows go."""

    entity_id: str
    has_sum: bool
    unit: str
    since: datetime | None  # the first hourly row
    fine_since: datetime | None  # the first 5-minute row; purged with the states

    @property
    def types(self) -> set[Any]:
        """The values the recorder gives: HA gives a sensor has_sum or has_mean, never both (sensor/recorder.py)."""
        return {"change"} if self.has_sum else {"mean", "min", "max"}


@dataclass(frozen=True, slots=True)
class Row:
    """One period of a breakdown: its values, and whether the asked window cuts its start or end."""

    start: datetime
    end: datetime
    values: Mapping[str, Any]
    cut_start: bool = False
    cut_end: bool = False


async def get_statistics(hass: HomeAssistant, unexposed: bool, args: ToolArgs, _context: llm.LLMContext) -> str:
    """Answer from the sensor's statistics over the asked range; `unexposed`: unexposed entities may be read."""
    instance = recorder.get_instance(hass)
    metadata = await _measured(hass, instance, args["entity_id"], unexposed)
    breakdown = args.get("breakdown", "none")
    try:
        start, end = asked_range(args, calendar_day=True)
    except ValueError as err:
        raise ToolError(str(err), learn=True) from err
    if breakdown != "none" and counts_back(args["start"]):
        start = dt_util.start_of_local_day(start)  # "7d" split by day means whole days

    lines = [f"{titled(hass, metadata.entity_id)} | {range_text(start, end)} local | unit: {metadata.unit or 'unknown'}"]
    total = await instance.async_add_executor_job(_statistic, hass, start, end, metadata)
    if not _has_value(total):
        note, total = await _coarser(hass, instance, start, end, metadata)
        lines.append(note)
    if metadata.since is not None and metadata.since - start >= timedelta(hours=1):
        lines.append(f"note: recorded only since {moment_text(metadata.since)}, so the values cover the time from then on")
    lines += _totals(total, metadata.unit)
    _LOGGER.debug("get_statistics: %s args=%s -> %s .. %s", metadata.entity_id, args, start, end)
    if breakdown != "none":
        period = _period_for_breakdown(end - start, breakdown)
        rows = await instance.async_add_executor_job(_rows_within, hass, start, end, metadata, period)
        lines += _breakdown(rows, metadata, period, breakdown)
    return "\n".join(lines)


async def _measured(
    hass: HomeAssistant, instance: recorder.Recorder, given: str, unexposed: bool
) -> Metadata:
    """What the recorder knows of the statistics of the entity called `given`."""
    entity_ids = entities_meant(hass, given, unexposed)
    found = await instance.async_add_executor_job(_metadata_of, hass, entity_ids)
    if found:
        return found[only_one(hass, given, list(found))]
    if not any(exists(hass, entity_id) for entity_id in entity_ids):
        raise unknown_entity(hass, given)
    raise ToolError(
        f"No long-term statistics for {listed(hass, entity_ids)}. Only entities with a state_class "
        "(measurement/total/total_increasing) are recorded; template and SQL sensors usually are not. Pick the "
        "underlying measuring entity, or use get_history for recent state changes.",
        learn=True,
    )


def _period_for_breakdown(span: timedelta, asked: str) -> Period:
    """Row size for a breakdown: coarsen before flooding the model."""
    for period in _BREAKDOWNS[_BREAKDOWNS.index(asked):]:
        if span / timedelta(days=_PERIOD_DAYS[period]) <= MAX_BREAKDOWN_ROWS:
            return period
    return "month"


async def _coarser(
    hass: HomeAssistant, instance: recorder.Recorder, start: datetime, end: datetime, metadata: Metadata
) -> tuple[str, dict[str, Any]]:
    """A note and the values of the whole hours, days, weeks or months the window touches.

    For a window without rows of its own: HA purges 5-minute statistics with the states, and imported statistics often
    carry daily rows only.
    """
    # A window up to now may only lack its first rows: a whole week instead of today would mislead.
    recent = dt_util.now() - end < timedelta(hours=1)
    for period in _COARSER[:1] if recent else _COARSER:
        rows = await instance.async_add_executor_job(_statistics, hass, start, end, metadata, period)
        if not any(_has_value(row) for row in rows):
            continue
        covered = f"{moment_text(rows[0]['start'])} to {moment_text(rows[-1]['end'])}"
        # Coarse rows can reach past the asked window, and an unqualified number would look exact.
        note = f"note: no data at finer resolution, so this uses whole {period} values, from {covered}"
        return note, _combined(rows)
    raise ToolError(
        f"{metadata.entity_id} has statistics but no recorded rows between {moment_text(start)} and {moment_text(end)}. The entity may "
        "have been added after that period or been unavailable; the newest values follow within 5 minutes."
    )


def _has_value(statistic: Mapping[str, Any]) -> bool:
    return any(statistic.get(kind) is not None for kind in ("change", "mean", "min", "max"))


def _combined(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Several rows' values as one: counted amounts added, averages averaged."""
    combine: dict[str, Callable[[list[float]], float]] = {"change": sum, "mean": mean, "min": min, "max": max}
    values = {kind: [row[kind] for row in rows if row.get(kind) is not None] for kind in combine}
    return {kind: combine[kind](found) for kind, found in values.items() if found}


def _totals(total: Mapping[str, Any], unit: str) -> list[str]:
    """The total of a counter, or the average, minimum and maximum of a measurement."""
    named = {"change": "total", "mean": "average", "min": "minimum", "max": "maximum"}
    return [
        f"{name}: {_fmt(total[kind])} {unit}".strip() for kind, name in named.items() if total.get(kind) is not None
    ]


def _breakdown(rows: list[Row], metadata: Metadata, period: Period, asked: str) -> list[str]:
    """The rows per period, at most MAX_BREAKDOWN_ROWS, with the highest one of a counter."""
    if period != asked:
        lines = [f"breakdown per {period} (asked per {asked}; the range is too long for {asked} rows):"]
    else:
        lines = [f"breakdown per {period}:"]
    for row in rows[:MAX_BREAKDOWN_ROWS]:
        values = row.values
        if metadata.has_sum:
            lines.append(f"  {_row_label(row, period)}: {_fmt(values.get('change'))}")
        else:
            lines.append(
                f"  {_row_label(row, period)}: avg {_fmt(values.get('mean'))} (min {_fmt(values.get('min'))}, "
                f"max {_fmt(values.get('max'))})"
            )
    if len(rows) > MAX_BREAKDOWN_ROWS:
        lines.append(f"  ... {len(rows) - MAX_BREAKDOWN_ROWS} more rows omitted")
    if metadata.has_sum and rows:
        best = max(rows, key=lambda row: row.values.get("change") or 0)
        lines.append(f"highest {period}: {_row_label(best, period)} ({_fmt(best.values.get('change'))} {metadata.unit})".strip())
    return lines


def _row_label(row: Row, period: Period) -> str:
    """The row's day, week or month; with its edge where the asked window cuts it."""
    start = dt_util.as_local(row.start)
    label = f"{start:%Y-%m}" if period == "month" else day_text(start)
    if period == "week":
        label = f"week from {label}"
    return cut_label(label, row.start if row.cut_start else None, row.end if row.cut_end else None)


def _fmt(value: float | None) -> str:
    """Trim float noise without hiding small values (0.00086666 -> 0.000867)."""
    if value is None:
        return "n/a"
    return f"{value:.6g}"


def _metadata_of(hass: HomeAssistant, entity_ids: list[str]) -> dict[str, Metadata]:
    """What the recorder knows of each entity's statistics; an entity without them is left out."""
    found = statistics.get_metadata(hass, statistic_ids=set(entity_ids))
    return {
        entity_id: Metadata(
            entity_id, bool(meta["has_sum"]), _unit(hass, entity_id, meta), _first_row(hass, Statistics, metadata_id),
            _first_row(hass, StatisticsShortTerm, metadata_id),
        )
        for entity_id, (metadata_id, meta) in found.items()
    }


def _unit(hass: HomeAssistant, entity_id: str, meta: Mapping[str, Any]) -> str:
    """The unit of the values HA gives: the one the sensor shows now, not the one its statistics are kept in."""
    if unit := statistics.get_display_unit(hass, entity_id, meta.get("unit_class"), meta["unit_of_measurement"]):
        return unit
    # Statistics can lack a unit; the live state knows it.
    state = hass.states.get(entity_id)
    return (state and state.attributes.get("unit_of_measurement")) or ""


def _first_row(
    hass: HomeAssistant, table: type[Statistics | StatisticsShortTerm], metadata_id: int
) -> datetime | None:
    """The time of the statistic's first row in the table; None without one."""
    with session_scope(hass=hass, read_only=True) as session:
        first = session.scalar(select(func.min(table.start_ts)).where(table.metadata_id == metadata_id))
    return None if first is None else dt_util.utc_from_timestamp(first)


def _statistic(hass: HomeAssistant, start: datetime, end: datetime, metadata: Metadata) -> dict[str, Any]:
    """The values over exactly this window: HA joins hourly rows with 5-minute ones at its edges."""
    first, last = _edge(start, metadata), _edge(end, metadata)
    if first >= last:
        return {}
    return statistics.statistic_during_period(hass, first, last, metadata.entity_id, metadata.types, None)


def _edge(when: datetime, metadata: Metadata) -> datetime:
    """Where the rows can cut a window, in UTC.

    Rows are per UTC hour, which a midnight in a time zone of half hours splits. Without 5-minute rows HA leaves that
    hour out on both sides; here it belongs to the day it begins in, as in HA's daily rows.
    """
    edge = dt_util.as_utc(when)
    hour = edge.replace(minute=0, second=0, microsecond=0)
    fine = metadata.fine_since is not None and metadata.fine_since <= hour
    if edge == hour or fine or when != dt_util.start_of_local_day(dt_util.as_local(when)):
        return edge
    return hour + timedelta(hours=1)


def _statistics(
    hass: HomeAssistant, start: datetime, end: datetime, metadata: Metadata, period: Period
) -> list[dict[str, Any]]:
    """The rows of every whole period the window touches."""
    if period == "hour":
        start = dt_util.as_utc(start).replace(minute=0, second=0, microsecond=0)
    result = statistics.statistics_during_period(
        hass, start, end - _JUST_BEFORE, {metadata.entity_id}, period, None, metadata.types
    )
    return [dict(row) for row in result.get(metadata.entity_id, [])]


def _rows_within(
    hass: HomeAssistant, start: datetime, end: datetime, metadata: Metadata, period: Period
) -> list[Row]:
    """The breakdown's rows, cut where the total is cut, so that they add up to it."""
    rows = []
    for values in _statistics(hass, start, end, metadata, period):
        row = Row(dt_util.utc_from_timestamp(values["start"]), dt_util.utc_from_timestamp(values["end"]), values)
        if row.start < start:
            row = replace(row, start=start, cut_start=True)
        if row.end > end:
            row = replace(row, end=end, cut_end=True)
        # HA's own row counts whole hours only.
        within_an_hour = any(_edge(edge, metadata).minute for edge in (row.start, row.end))
        if row.cut_start or row.cut_end or within_an_hour:
            row = replace(row, values=_statistic(hass, row.start, row.end, metadata))
        rows.append(row)
    # A day has no hourly row in its first hour: its 5-minute rows are in the total, so they get a row too.
    today = max(start, dt_util.start_of_local_day(dt_util.as_local(end - _JUST_BEFORE)))
    if not rows or rows[-1].end <= today:
        values = _statistic(hass, today, end, metadata)
        if _has_value(values):
            rows.append(Row(today, end, values, cut_end=True))
    return rows


GET_STATISTICS: ToolSpec[bool] = ToolSpec(
    name="get_statistics",
    description=(
        "Answer questions about measured values over time: energy or water "
        "consumed, average temperature or power, highest/lowest. Works for any "
        "range from minutes to years. Give the entity_id, or the entity's name "
        "as the live context shows it, and the time range; "
        "the answer comes back computed, with its unit. For yesterday pass "
        "start='yesterday'; for a named date pass that date (2030-01-15). Either "
        "way leave end out - it means that whole calendar day, not the last 24 "
        "hours. Never compute a date yourself. Set breakdown='day' or "
        "'month' only when the user wants the values split per day or month, "
        "otherwise leave it out and get a single total or average. This is the "
        "only way to answer 'how much', 'on average' or 'compared "
        "to last week' - current readings come from the live context instead."
    ),
    parameters=probatio.Schema(
        {
            probatio.Required("entity_id"): str,
            probatio.Required("start"): str,
            probatio.Optional("end"): str,
            probatio.Optional("breakdown"): probatio.In(["none", "day", "month"]),
        }
    ),
    run=get_statistics,
    annotations=READ_ONLY,
)
