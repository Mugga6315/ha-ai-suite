"""The words and grammar every language module gives, by the part of AI Suite that reads them. No HA imports.

A `str` field is a regular expression with its own word boundaries, unless its comment says plain word list (the
reading module bounds it). An empty field: the language has no such words or grammar.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Days:
    """The days a request names (decider/days.py)."""

    weekdays: tuple[str, str, str, str, str, str, str]  # Monday first; plain word lists
    today: str
    tomorrow: str
    day_after_tomorrow: str
    next_days: str  # the next few days, this week
    weekend: str
    next_week: str  # the calendar week after this one
    yesterday: str
    day_before_yesterday: str


@dataclass(frozen=True, slots=True)
class Time:
    """Words that put a question in the past or ask for a time (decider/calendar.py, decider/command.py)."""

    past: str  # last, yesterday, earlier, ago
    past_verbs: str  # verbs in the past tense a question may open with
    when: str
    time_question: str  # what time, how long
    window: str  # a window's word before a count and a time unit (the last 3 days); plain word list
    time_units: str  # plain word list
    clock: str  # the word after an hour that makes it a clock time; plain word list
    months: str  # the full names of the twelve months; plain word list
    day_suffix: str  # what may follow a day's number directly (the dot, st, th); empty: nothing
    day_month_link: str  # the word that may stand between a day and its month (the 13th of May); plain word list


@dataclass(frozen=True, slots=True)
class Calendar:
    """What a calendar question asks besides a day or an entry's name (decider/calendar.py)."""

    next_up: str  # the entries coming next, none named: what's next, upcoming
    last_up: str  # the most recent entries, none named: my last appointment
    words: frozenset[str]  # words for an entry or the calendar itself, never part of an entry's name
    several: str  # the plural of an entry word: a question for more than one
    filler: frozenset[str]  # the other words of a question that names nothing: what, is, my, on


@dataclass(frozen=True, slots=True)
class Reads:
    """What a question about a device's state asks (decider/command.py, decider/decision.py)."""

    temperature: str
    humidity: str
    air_quality: str  # the air as good or bad; no device with air in its name
    battery: str
    degrees: str  # the unit after a number; plain word list
    percent: str  # the unit after a number; plain word list
    many: str  # all, every
    outdoors: str
    so_far: str  # an amount so far: today, so far
    now: str  # a rate now: now, currently
    follow_up_opener: str  # a word a follow-up may start with before its "and" (ok); bounded after only
    follow_up_and: str  # the word a follow-up starts with (and, what about); bounded after only
    there: str
    why: str


@dataclass(frozen=True, slots=True)
class Requests:
    """Words in a request that change what it asks (decider/form.py, decider/household.py)."""

    half: str  # a half in a percent slot
    stop: str  # a request to stop
    negation: str
    question: str  # how a question about something opens, no request put as one ("can you")
    colours: dict[str, str]  # the words for a colour to Home Assistant's names (CSS)
    more_than_a_switch: str  # what on and off cannot do, `colours` and comparatives aside: an amount, blinking, one device only
    follow_up: frozenset[str]  # every word of a request that only continues the one before: on, louder, to, percent
    bare: frozenset[str]  # with `follow_up`, words of a request that names no device, room or thing: open, now, yes


@dataclass(frozen=True, slots=True)
class Rooms:
    """Room words (decider/rooms.py, decider/media.py)."""

    words: str  # rooms and floors, also inside compounds
    before_room: str  # the words before a room's name (in the); plain word list
    kinds: dict[str, str]  # by kind of room, the same keys in every language: its words, also inside compounds
    kind_parts: dict[str, str]  # by kind of room: what else in an area's name may stand for it (Living/Dining Room)
    several: str  # a word of an area that holds several rooms: a floor, a house, a flat
    elsewhere: str  # what makes a sentence that names a room one about the others: everywhere, except, only in


@dataclass(frozen=True, slots=True)
class Locks:
    """Whether a text says to lock or to unlock (decider/locks.py)."""

    unlocked: str
    locked: str
    split: str = ""  # a split verb: the lock verb first, its particle last in the group "particle"; empty: none
    unlock_particles: frozenset[str] = frozenset()  # the particles of `split` that unlock


@dataclass(frozen=True, slots=True)
class Orders:
    """What tells an order from a question, a report, a condition or a "don't" (decider/orders.py)."""

    imperative: str  # verbs that open an order
    polite: str  # orders put as a question or a wish
    asks_or_tells: str  # auxiliary and question words: with them a sentence asks or tells how something is
    condition: str
    leave: str  # to leave something as it is
    or_not: str  # what ends a statement as a question, or offers both answers
    lasting: str  # what makes a "don't" one for good: never, from now on, remember
    not_so: str  # a negation that asks for less, no "don't"
    opening: str  # words before an order that say nothing about it
    state_opens: str  # the verbs that open a question for a state
    state: str  # the states such a question names
    beside_state: frozenset[str]  # what else it may hold, a device's and a room's names aside


@dataclass(frozen=True, slots=True)
class Directions:
    """Whether a text says on or off, open or close, sound off or on (decider/directions.py)."""

    on: str
    off: str
    open: str
    close: str
    mute: str
    unmute: str  # wins over `mute`, whose words it may hold


@dataclass(frozen=True, slots=True)
class Covers:
    """Words for a cover, by what it may be (decider/command.py)."""

    doors: str  # doors, gates, garages, windows
    any_door: str  # those of `doors` that say nothing about which one
    shades: str  # what shades a window


@dataclass(frozen=True, slots=True)
class Lists:
    """How a request names a list and its item (decider/lists.py); plain word lists unless said otherwise."""

    tick_off: str  # a regular expression
    delete: str  # a regular expression
    add: str  # the verbs that start a request to add
    need: str  # the phrases that start a request for something needed (we need)
    to_list: str  # the prepositions before the list's name
    list_owners: str  # the articles and possessives before the list's name
    list: str  # the word the list's name ends in
    item_articles: str  # the article before a new item
    is_on: str  # the words that start a question whether an item is on a list
    still: str
    asked_articles: str  # the article before the item asked about
    pronouns: frozenset[str]  # words that stand for an item instead of naming one


@dataclass(frozen=True, slots=True)
class Media:
    """How a request names what to play (decider/media.py); plain word lists, `play_not` aside."""

    play: str  # the words that start a request to play
    play_not: str  # a request not to play something
    play_end: str  # the closing particle or verb of a request to play
    play_last: str  # the verb to play at the end of a request
    filler: str  # words between the verb and the name: mal, mir
    put_on: str  # to play something by switching it on, the name as `name`
    kind_articles: str
    kinds: str  # playlist, album, song
    by: str  # between a title and its artist
    anything: frozenset[str]  # music in general, no item
    skip_articles: str
    queue: str  # a place in the queue: next, previous, last
    again: str


@dataclass(frozen=True, slots=True)
class Lights:
    """Light words (decider/naming.py); plain word lists."""

    words: str  # inside compounds too
    generic: str  # light as such, no kind of light
    of_the_room: str  # those of `generic` that mean a room's lights, not one lamp
    not_a_kind: frozenset[str]  # words before a light word that make no kind of light


@dataclass(frozen=True, slots=True)
class Numbers:
    """Number words (decider/decision.py)."""

    units: dict[str, int]  # two to nine
    one: str  # the word for one, counted only inside a compound (alone it is an article)
    teens: dict[str, int]  # ten to nineteen
    tens: dict[str, int]  # twenty to ninety, and a hundred
    compound: str = ""  # a compound number word, the groups "unit" and "tens" filled from the lists above; empty: none


@dataclass(frozen=True, slots=True)
class Levels:
    """How a request says whether its number is a level or an amount to change one by (decider/levels.py)."""

    higher: str  # comparatives for a higher level, sure after an amount: 20 percent brighter
    lower: str  # comparatives for a lower level
    up: str  # other words for a higher level, sure only with the amount's own word: up by 20 percent
    down: str  # other words for a lower level
    more: str  # words for an amount that leave the way open: more, less, further, another
    at: str  # the word before a level: to 20 percent
    by: str  # the word before an amount: by 20 percent
    partly: str  # how far without a number: a bit, half way


@dataclass(frozen=True, slots=True)
class Timers:
    """How a request names a timer and says how long it runs (decider/timer.py); plain word lists."""

    word: str  # the words for a timer
    filler: frozenset[str]  # every other word of a request that only starts a timer: verbs, articles, prepositions
    seconds: str
    minutes: str
    hours: str
    one: str  # the words for one before a unit (a minute, an hour)
    half: str  # a half before a unit
    one_and_a_half: str
    joins: str  # the word between two parts of one duration (and)
    delay: str  # the word before a duration after which something is to happen (in)
    for_a_while: str  # the word before a duration something is to last (for)
    other_times: str  # any other time beside a duration: daily, always, tomorrow, at 6
    unread: str  # words, days aside, that leave a time in an order whose times were read: soon, at night
    then: str  # the words that join a second order to the first: and, then
    follows: str  # those of `then` before what is to follow the first order
    after: str  # the word before a duration counted from the first order
    ending: frozenset[str]  # what the order that follows may say beside on or off: again; a pronoun may mean another device


@dataclass(frozen=True, slots=True)
class Replies:
    """What AI Suite says itself: the decider's replies (decider/decision.py), a failed Emby start (tools/emby.py)."""

    speech: dict[str, str]  # by reply: the sentence, its slots in braces
    media_labels: dict[str, str]  # by media attribute: its label
    decimal_comma: bool


@dataclass(frozen=True, slots=True)
class Language:
    """One language: its name and every word list and grammar rule of it that AI Suite reads."""

    name: str  # in English, as prompts name it
    polite: str  # please; plain word list
    stopwords: frozenset[str]  # words no device name is told by
    function_words: frozenset[str]  # common words only this language has, to tell a reply's language
    days: Days
    time: Time
    calendar: Calendar
    reads: Reads
    requests: Requests
    rooms: Rooms
    locks: Locks
    orders: Orders
    directions: Directions
    covers: Covers
    lists: Lists
    media: Media
    lights: Lights
    numbers: Numbers
    levels: Levels
    timers: Timers
    replies: Replies
    transliteration: dict[str, str] = field(default_factory=dict)  # letter -> its ASCII spelling, for file names
