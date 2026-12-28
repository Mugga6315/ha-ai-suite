"""English. No HA imports."""

from .words import (
    Calendar,
    Covers,
    Days,
    Directions,
    Language,
    Levels,
    Lights,
    Lists,
    Locks,
    Media,
    Numbers,
    Orders,
    Reads,
    Replies,
    Requests,
    Rooms,
    Time,
    Timers,
)

_VERB = r"\b(?:turn|switch|put|flip|power|shut)\s+(?:(?:it|them|this|that)\s+)?"
_ENDS = r"(?=\s*(?:$|[,.!?]|(?:please|again|now|in|at|for|and|then|here|upstairs|downstairs)\b))"

LANGUAGE = Language(
    name="English",
    polite="please",
    stopwords=frozenset({
        "the", "a", "an", "in", "on", "of", "to", "at", "is", "are", "it", "its", "my", "and", "or", "please", "turn",
        "switch", "set", "make", "what", "how", "much",
    }),
    function_words=frozenset({
        "the", "is", "and", "not", "i", "it", "you", "are", "a", "no", "there", "has", "have", "been", "your", "now",
        "on", "of", "to", "today", "off", "this", "that", "with", "for", "from", "at", "by", "were",
        "does", "did", "what", "which", "how", "when", "where", "my", "us", "they", "or", "but", "if", "can",
        "could", "would", "should", "about", "just", "only", "currently", "tomorrow", "yesterday", "please", "thanks",
    }),
    days=Days(
        weekdays=("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
        today=r"\b(?:today|tonight)\b",
        tomorrow=r"\btomorrow\b",
        day_after_tomorrow=r"day after tomorrow",
        next_days=r"\b(?:next|coming) (?:few )?days\b|\bthis week\b",
        weekend=r"weekend",
        next_week=r"\b(?:next|coming) week\b",
        yesterday=r"\byesterday\b",
        day_before_yesterday=r"\bday before yesterday\b",
    ),
    time=Time(
        past=r"\b(?:last|yesterday|earlier|ago)\b",
        past_verbs=r"\b(?:was|were|did)\b",
        when=r"\bwhen\b",
        time_question=r"\b(?:what time|how long)\b",
        window=r"last|past|next|coming",
        time_units=r"seconds?|minutes?|hours?|days?|weeks?|months?|years?",
        clock=r"am|pm|a\.m\.|p\.m\.|o'clock",
        day_suffix=r"st|nd|rd|th",
        day_month_link=r"of",
        months=r"january|february|march|april|may|june|july|august|september|october|november|december",
    ),
    calendar=Calendar(
        next_up=r"\bnext\b|\bupcoming\b|\bcoming up\b",
        last_up=r"\blast\b|\blatest\b|\bmost recent\b",
        words=frozenset({"appointment", "appointments", "calendar", "event", "events", "entry", "entries"}),
        several=r"\bappointments\b|\bevents\b|\bentries\b",
        filler=frozenset({
            "what", "s", "which", "when", "is", "are", "was", "were", "do", "did", "i", "have", "had", "has", "there",
            "on", "in", "at", "for", "my", "our", "the", "a", "an", "me", "up", "please", "schedule", "agenda",
        }),
    ),
    reads=Reads(
        temperature=r"temperature|\b(?:hot|cold)\b",
        humidity=r"humid",
        air_quality=(
            r"\bair quality\b|\bstuffy\b|\b(?:bad|good|stale) air\b|"
            r"\bhow(?:'s| is) the air(?=\s*(?:[.,!?]|$)|\s+(?:in|at|here|today|now|outside|inside|upstairs|downstairs)\b)|"
            r"\bthe air\s+(?:(?:in|at|here|outside|inside|upstairs|downstairs|still|too|so|very|really)\b.*\s)?"
            r"(?:good|bad|fresh|stale|clean|ok|okay|fine|healthy)\b"
        ),
        battery=r"\bbatter(?:y|ies)\b",
        degrees=r"degrees?",
        percent=r"percent",
        many=r"\b(?:all|every|each)\b",
        outdoors=r"\b(?:outside|outdoors?)\b",
        so_far=r"\b(?:today|so far)\b",
        now=r"\b(?:right now|now|currently|current)\b",
        follow_up_opener=r"ok(?:ay)?\b",
        follow_up_and=r"(?:and|what about)\b",
        there=r"\bthere\b",
        why=r"\bwhy\b|\bhow come\b",
    ),
    requests=Requests(
        half=r"\bhalf\b",
        stop=r"\bstop\b",
        # The contraction with any mark for the apostrophe, or none.
        negation=r"\b(?:not|never|nevermind|no|none|nothing|cannot|(?:do|does|did|wo|ca|should|must)n\W?t)\b|n['’]t\b",
        question=(
            r"^\W*(?:(?:and|but|so|ok|okay|hey)\b\W*)*(?:is|are|am i|was|were|does|did|has|how|what|which|who|where|when|why|"
            r"(?:do|have) (?:i|we|you|they)|(?:should|shall) (?:i|we))\b"
        ),
        colours={colour: colour for colour in (
            "red", "green", "blue", "yellow", "orange", "purple", "violet", "pink", "turquoise",
        )},
        more_than_a_switch=(
            r"\b(?:white|colou?r\w*|blink\w*|flash\w*|toggle|speed|"
            r"percent|only|low|medium|high|slow\w*)\b|%"
        ),
        follow_up=frozenset({
            "on", "off", "back", "again", "and", "please", "it", "that", "a", "bit", "little", "much", "more", "less",
            "turn", "switch", "make", "set", "put", "to", "by", "up", "down", "louder", "quieter", "brighter",
            "darker", "dimmer", "warmer", "cooler", "colder", "higher", "lower", "percent", "degree", "degrees", "stop",
            "pause", "open", "close",
        }),
        bare=frozenset({
            "now", "quickly", "once", "do", "go", "can", "could", "you", "them", "this", "the", "shut", "raise", "opened",
            "closed", "dim", "in", "here", "there", "about", "ok", "okay", "yes", "yeah", "yep", "sure", "just", "simply", "so", "well",
            "then", "thanks", "thank", "hey", "hi", "hello", "sorry", "let", "s",
        }),
    ),
    rooms=Rooms(
        words=(
            r"room|kitchen|bath|toilet|cellar|basement|hall|corridor|stair|attic|loft|laundry|yard|patio|terrace|"
            r"balcony|porch|office|study|nursery|pantry|closet|workshop|shed\b|house\b|upstairs|downstairs|"
            r"\b(?:ground|first|second|top|upper|lower) floor"
        ),
        before_room=r"in the|in|on the",
        kinds={
            "attic": r"\battic|\bloft",
            "balcony": r"balcony",
            "basement": r"basement|cellar",
            "bathroom": r"\bbath(?:room)?|toilet",
            "bedroom": r"bedroom",
            "dining room": r"dining ?room",
            "garage": r"garage",
            "garden": r"garden|\b(?:back)?yard",
            "guest room": r"guest ?(?:bed)?room",
            "hallway": r"hallway|\bhall\b|corridor",
            "kids room": r"\b(?:kid|child)\w*(?:'?s?'?) (?:bed)?room|nursery",
            "kitchen": r"kitchen",
            "laundry": r"laundry",
            "living room": r"living ?room|lounge",
            "office": r"office|\bstudy\b",
            "terrace": r"terrace|patio|porch",
        },
        kind_parts={
            "bathroom": r"\bbath|shower|restroom|\bwc\b|powder",
            "bedroom": r"\bbed",
            "dining room": r"\bdining",
            "guest room": r"\bguest",
            "hallway": r"\bhall|entrance|entry|foyer|landing|stair",
            "kids room": r"\bkid|\bchild|\bbaby",
            "laundry": r"utility",
            "living room": r"\bliving|family",
            "office": r"\bstudy",
        },
        several=r"house|floor|flat\b|apartment|studio|storey|upstairs|downstairs|annex",
        elsewhere=(
            r"\b(?:except|excluding|apart from|outside of|everywhere|anywhere|elsewhere|others?|but|"
            r"only (?:in|on|the))\b"
        ),
    ),
    locks=Locks(
        unlocked=r"\bunlock",
        locked=r"\block|deadbolt",
    ),
    orders=Orders(
        imperative=(
            r"turn|switch|put|set|make|close|shut|open|lock|unlock|dim|raise|lower|pull|let|start|stop|play|pause|mute|"
            r"unmute|skip|kill|bring|move|flip|power|get|increase|decrease|crank|activate|deactivate"
        ),
        polite=(
            r"\b(?:can|could|would|will) you\b|\bi(?:'d| would) like\b|\bi (?:want|need)\b|\bdo me a favou?r\b|\bmake sure\b"
        ),
        asks_or_tells=(
            r"is|are|was|were|been|do|does|did|has|had|have|should|shall|must|may|might|can|could|would|will|i|"
            r"i've|i'm|it's|that's|what's|how|what|which|who|where|why|whether|someone|somebody|anyone|anybody|"
            r"remember|remind|forget|still|opens|closes|locks|works|opened|closed|locked|unlocked|turned|switched"
        ),
        condition=r"if|when|once|unless|until|while|before|after|as soon as|in case",
        leave=r"\b(?:leave|keep)\b",
        or_not=r"\bright\W*$|\bor not\W*$|\b(?:on|open|up) or (?:off|closed|shut|down)\b|\b(?:off|closed|shut|down) or (?:on|open|up)\b",
        lasting=(
            r"remember|note|always|never|ever|from now on|future|every\w*|each|any ?more|mornings?|evenings?|nights?|rule"
        ),
        not_so=r"\bnot (?:quite )?(?:so|as|too|that)\b",
        opening=r"yes|yeah|ok|okay|please|hey|and|but|so|then|now|just|go ahead and|actually",
        state_opens=r"is",
        state=r"on|off|open|closed|shut|locked|unlocked|up|down|running",
        beside_state=frozenset({"the", "it", "in", "at", "still", "already", "now", "currently", "right", "also", "here", "please"}),
    ),
    directions=Directions(
        # "on" and "out" also stand before a place: as a particle they follow the verb or end what they belong to.
        on=rf"{_VERB}on\b|\bon\b{_ENDS}",
        off=rf"\boff\b|{_VERB}out\b|\bout\b{_ENDS}",
        open=r"\b(?:open|raise|up|extend)\b",
        close=r"\b(?:closed?|shut|lower|down|retract)\b",
        mute=(
            r"\bmut(?:e|ed|ing)\b|\bsilen|\bquiet\b|\b(?:sound|audio)\b.*\boff\b|\boff\b.*\b(?:sound|audio)\b"
        ),
        unmute=(
            r"\bun-?mut|^(?!.*\boff\b).*\b(?:sound|audio)\b.*\b(?:on|back)\b|\bon\b.*\b(?:sound|audio)\b|"
            r"\bmut(?:e|ed|ing)\b.*\boff\b|\b(?:off|stop|end|remove)\b.*\bmut"
        ),
    ),
    covers=Covers(
        doors=r"\b(?:garage|(?:front|back|side|main) doors?|\w*doors?|gates?|barrier|hatch|driveway|windows?|skylight)\b",
        any_door=r"\b(?:doors?|gates?|windows?)\b",
        shades=r"\b(?:\w*blinds?|shades?|shutters?|curtains?|drapes?|awnings?|screens?|covers?|sunscreens?)\b",
    ),
    lists=Lists(
        tick_off=r"\b(?:check|tick)(?:ed)?\s+off\b|\bmark\w*\b.*\b(?:done|complete)",
        delete=r"\b(?:delete|remove)",
        add=r"add|put",
        need=r"we need|i need",
        to_list=r"to|on|onto|in",
        list_owners=r"the|my|our",
        list=r"list",
        item_articles=r"some|a|an|the",
        is_on=r"is there|are there|is|are|do we have|have we got",
        still=r"still",
        asked_articles=r"the|some|any",
        pronouns=frozenset({"it"}),
    ),
    media=Media(
        play=r"play|start(?: playing)?|put on|i want to (?:hear|listen to)|i'd like to hear",
        play_not=(
            r"^\W*(?:please )?(?:(?:can|could|would) you )?(?:please )?(?:do not|don\W?t|never|not) (?:play|start|put on)\b(?! now\b)|"
            r"\bno music\b"
        ),
        play_end=r"",
        play_last=r"",
        filler=r"",
        put_on=r"(?:put|turn|switch) (?P<name>.+) on",
        kind_articles=r"the|a",
        kinds=r"playlist|album|song|track|radio station",
        by=r"by",
        anything=frozenset({"music", "radio", "something", "songs", "some music", "some songs"}),
        skip_articles=r"the",
        queue=r"next|previous|last",
        again=r"again",
    ),
    lights=Lights(
        words=r"light|lamp",
        of_the_room=r"light|lights|lighting",
        generic=r"light|lights|lamp|lamps|lighting",
        not_a_kind=frozenset({"the", "all", "my", "our", "these", "those", "turn", "switch", "dim", "set"}),
    ),
    numbers=Numbers(
        units={"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9},
        one="one",
        teens={"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
               "seventeen": 17, "eighteen": 18, "nineteen": 19},
        tens={"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
              "ninety": 90, "hundred": 100},
        compound=r"\b(?P<tens>{tens})[- ](?P<unit>{units})\b",
    ),
    levels=Levels(
        higher=r"brighter|louder|warmer|higher|faster",
        lower=r"dimmer|darker|quieter|softer|colder|cooler|lower|slower",
        up=r"up|increase|raise",
        down=r"down|decrease|reduce|dim",
        more=r"more|less|further|another|again|extra|additional",
        at=r"to",
        by=r"by",
        partly=r"bit|little|touch|crack|slightly|partly|partially|partway|some|half\w*",
    ),
    timers=Timers(
        word=r"timer",
        filler=frozenset({
            "set", "start", "make", "give", "can", "could", "you", "me", "us", "please", "a", "an", "the",
            "for", "of", "with", "to", "in",
        }),
        seconds=r"seconds?|secs?|s",
        minutes=r"minutes?|mins?",
        hours=r"hours?|hrs?|h",
        one=r"one|an?",
        half=r"half an?|half",
        one_and_a_half=r"one and a half",
        joins=r"and",
        delay=r"in",
        for_a_while=r"for",
        other_times=r"daily|every\w*|each|always|permanently|today|tonight|tomorrow|later|at \d+",
        unread=(
            r"hours?|minutes?|mins?|seconds?|secs?|quarters?|days?|weeks?|months?|moments?|while|bit|soon|shortly|noon|"
            r"midnight|o'clock|[ap]m|eventually|sometime|afterwards|overnight|weekdays|weekly|monthly|hourly|regularly|twice|"
            r"(?:at|by|in the|this|during the) (?:night|morning|afternoon|evening|day|sunset|sunrise|dusk|dawn|bedtime)|"
            r"(?:at|around|about|by|from|past|in) \d+|\d+:\d+"
        ),
        then=r"and|then|but|or|before|after|until|till",
        follows=r"and|then|but",
        after=r"after",
        ending=frozenset({"again", "back", "then", "please"}),
    ),
    replies=Replies(
        speech={
            "read_state": "{name} is {value}.",
            "read_climate": "{name} is at {current}, set to {target}.",
            "read_weather": "{name}: {condition}, {temperature}.",
            "read_media": "{name} is {state}: {playing}.",
            "playback_not_started": "Playback on {player} could not be started.",
            "timer_done": "The timer is done.",
            "timer_done_named": "The {name} timer is done.",
            "timer_title": "Timer",
            "command_failed": "The command for {target} planned for {time} did not work.",
            "command_failed_untargeted": "The command planned for {time} did not work.",
            "command_failed_title": "Command for later",
        },
        media_labels={"media_title": "title", "media_artist": "artist", "media_album_name": "album"},
        decimal_comma=False,
    ),
)
