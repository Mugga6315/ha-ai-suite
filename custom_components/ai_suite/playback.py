"""What a media player plays after a play request: actions only send it, the player's state says whether it started."""

import asyncio
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.media_player import (
    ATTR_MEDIA_ALBUM_NAME,
    ATTR_MEDIA_ARTIST,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_DURATION,
    ATTR_MEDIA_POSITION,
    ATTR_MEDIA_POSITION_UPDATED_AT,
    ATTR_MEDIA_TITLE,
    MediaPlayerState,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import async_track_state_change_event

# How long a player gets to report that it plays. A stream that buffers longer reads as not started.
START_TIMEOUT_S = 5.0
# An item whose beginning lies this much later than before was started again; less is a player's inexact position.
_RESTARTED_S = 2.0


@dataclass(frozen=True, slots=True)
class Playback:
    """What a player showed: its state and the item it had."""

    state: str | None
    item: tuple[str | None, str | None]  # media_content_id, media_title
    began: float | None = None  # when the item began, by the position the player reports; a timestamp


def playback_of(state: State | None) -> Playback:
    """The player's playback as it is now (before a play request)."""
    if state is None:
        return Playback(None, (None, None))
    item = (state.attributes.get(ATTR_MEDIA_CONTENT_ID), state.attributes.get(ATTR_MEDIA_TITLE))
    return Playback(state.state, item, _began(state))


async def async_started(hass: HomeAssistant, entity_id: str, before: Playback) -> State | None:
    """The player's state once it plays another item than `before`'s, or that one from its start; None when it does not play.

    A player that plays at the timeout counts as started, as not every one reports a position: `unchanged` tells.
    """
    changed = asyncio.Event()

    @callback
    def check(event: Event[EventStateChangedData]) -> None:
        if _started(event.data["new_state"], before):
            changed.set()

    unsubscribe = async_track_state_change_event(hass, entity_id, check)
    try:
        if not _started(hass.states.get(entity_id), before):
            async with asyncio.timeout(START_TIMEOUT_S):
                await changed.wait()
    except TimeoutError:
        pass
    finally:
        unsubscribe()
    state = hass.states.get(entity_id)
    return state if state is not None and state.state == MediaPlayerState.PLAYING else None


def unchanged(state: State, before: Playback) -> bool:
    """Whether the player plays on what it played before the request, by all it reports."""
    return before.state == MediaPlayerState.PLAYING and not _other_or_restarted(state, before)


def _started(state: State | None, before: Playback) -> bool:
    if state is None or state.state != MediaPlayerState.PLAYING:
        return False
    return before.state != MediaPlayerState.PLAYING or _other_or_restarted(state, before)


def _other_or_restarted(state: State, before: Playback) -> bool:
    now = playback_of(state)
    if now.item != before.item:
        return True
    return now.began is not None and before.began is not None and now.began - before.began > _RESTARTED_S


def _began(state: State) -> float | None:
    """When the item began; None for one without a length: a live stream's position says nothing."""
    position = state.attributes.get(ATTR_MEDIA_POSITION)
    updated_at = state.attributes.get(ATTR_MEDIA_POSITION_UPDATED_AT)
    if position is None or not isinstance(updated_at, datetime) or not state.attributes.get(ATTR_MEDIA_DURATION):
        return None
    return updated_at.timestamp() - float(position)


def now_playing(state: State) -> str:
    """The item a playing player shows, as "Title by Artist (Album)"; empty when it shows none."""
    title, artist, album = (state.attributes.get(key) for key in (ATTR_MEDIA_TITLE, ATTR_MEDIA_ARTIST,
                                                                 ATTR_MEDIA_ALBUM_NAME))
    text = " by ".join(part for part in (title, artist) if part)
    return f"{text} ({album})" if text and album else text or (album or "")


def names(state: State, name: str) -> bool:
    """Whether the playing item's title, artist or album holds `name` (case ignored)."""
    wanted = name.casefold()
    return any(wanted in str(state.attributes.get(key) or "").casefold()
               for key in (ATTR_MEDIA_TITLE, ATTR_MEDIA_ARTIST, ATTR_MEDIA_ALBUM_NAME))
