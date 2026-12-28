"""German. No HA imports."""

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

LANGUAGE = Language(
    name="German",
    polite="bitte",
    stopwords=frozenset({
        "der", "die", "das", "den", "dem", "des", "ein", "eine", "im", "in", "am", "an", "auf", "aus", "ist", "sind",
        "es", "mach", "mache", "schalte", "stell", "bitte", "und", "oder", "wie", "was", "viel", "hoch",
    }),
    # Not "was" and "an" (English too), nor "du", "des", "den", "er", "um", "bis" (other languages' too): they would
    # count for the wrong language.
    function_words=frozenset({
        "der", "die", "das", "ist", "und", "nicht", "ich", "im", "es", "wird", "ein", "eine", "kein", "keine", "auf",
        "mit", "gibt", "sind", "habe", "dein", "deine", "wurde", "jetzt", "leider", "heute",
        "dem", "einen", "einem", "einer", "eines", "keinen", "keiner", "sie", "wir", "ihr", "wer",
        "euch", "mir", "dir", "mich", "dich", "sich", "mein", "meine", "meinen", "deinen", "deinem", "deiner", "hat",
        "haben", "hast", "bist", "waren", "wurden", "werden", "kann", "für", "von", "vom", "zu", "zum", "zur", "bei",
        "beim", "nach", "aus", "über", "oder", "aber", "auch", "noch", "nur", "wie", "wann", "wo",
        "welche", "welcher", "welches", "viel", "schon", "wieder", "gerade", "gestern", "morgen", "uhr", "bitte",
    }),
    days=Days(
        weekdays=("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag|sonnabend", "sonntag"),
        today=r"\bheute\b",
        tomorrow=r"(?<!heute )\bmorgen\b",  # "heute morgen" is this morning
        day_after_tomorrow=r"übermorgen|uebermorgen",
        next_days=r"\b(?:nächsten|naechsten|kommenden) tagen?\b|\bdiese woche\b",
        weekend=r"wochenende",
        next_week=r"\b(?:nächste[nr]?|naechste[nr]?|kommende[nr]?) woche\b",
        yesterday=r"\bgestern\b",
        day_before_yesterday=r"\bvorgestern\b",
    ),
    time=Time(
        past=r"\b(?:letzte[nrms]?|vorhin|gestern|zuletzt)\b",
        past_verbs=r"\b(?:war|warst|waren|hatten?|lief(?:en)?)\b",
        when=r"\bwann\b",
        time_question=r"\b(?:um wie viel uhr|wie lange)\b",
        window=r"letzten|vergangenen|nächsten|kommenden",
        time_units=r"sekunden?|minuten?|stunden?|tagen?|tage|wochen?|monaten?|monate|jahren?|jahre",
        clock=r"uhr",
        day_suffix=r"\.",
        day_month_link="",
        months=r"januar|februar|märz|maerz|april|mai|juni|juli|august|september|oktober|november|dezember",
    ),
    calendar=Calendar(
        next_up=r"\b(?:als )?n(?:ä|ae)chste[nrs]?\b|\bdemn(?:ä|ae)chst\b|\b(?:bevor|an)stehende?[nrs]?\b",
        last_up=r"\bletzte[mnrs]?\b|\bzuletzt\b",
        words=frozenset({"termin", "termine", "kalender", "eintrag", "einträge", "eintraege"}),
        several=r"\btermine\b|\beinträge\b|\beintraege\b",
        filler=frozenset({
            "was", "welche", "welcher", "welches", "wann", "wie", "gibt", "es", "steht", "stehen", "stand", "standen",
            "kommt", "kommen", "an", "als", "ist", "sind", "war", "waren", "hatte", "hatten", "habe", "hab", "ich",
            "mir", "mein", "meine", "meinem", "meinen", "meiner", "wir", "uns", "unser", "unsere", "unserem",
            "unseren", "der", "die", "das", "dem", "den", "des", "ein", "eine", "einen", "einem", "im", "in", "auf",
            "vor", "noch", "denn", "mal", "bitte", "da", "dann", "programm", "plan",
        }),
    ),
    reads=Reads(
        temperature=r"temperatur|\b(?:warm|kalt|heiß|heiss)\b",
        humidity=r"feucht",
        air_quality=(
            r"luftqualität|luftqualitaet|luftgüte|\bstickig|\bwie ist (?:denn )?die luft\b(?!-)|"
            r"\bluft\b(?!-).*\b(?:gut|schlecht|frisch|verbraucht|sauber|okay|in ordnung)\b|"
            r"\b(?:gute|schlechte|verbrauchte) luft\b"
        ),
        battery=r"batterie|akku",
        degrees=r"grad",
        percent=r"prozent",
        many=r"\b(?:alle[nrs]?|jede[nrms]?)\b",
        outdoors=r"außen|aussen|draußen|draussen",
        so_far=r"\b(?:heute|bisher)\b",
        now=r"\b(?:aktuell\w*|jetzt|gerade|momentan)\b",
        follow_up_opener=r"gut\b",
        follow_up_and=r"und\b",
        there=r"\bdort\b",
        why=r"\b(?:warum|wieso|weshalb|weswegen)\b",
    ),
    requests=Requests(
        half=r"\b(?:halbe?[nr]?|hälfte)\b",
        stop=r"\b(?:stopp?e?n?|anhalten)\b|"
             # To hold something: with its particle at the end of the clause and no other verb between.
             r"(?:\bhalte|(?:^|[,.;!?])\s*(?:bitte )?halt)\b"
             r"(?:(?!\b(?:mach|schalt|stell|dreh|knips|spiel|lass)e?\b)[^,.;!?])*\ban\b(?=\s*(?:[,.;!?]|$))",
        negation=r"\b(?:nicht|nich|net|ned|nit|nimmer|nichts|nix|ncht|nciht|nie|niemals|kein\w*)\b",
        question=(
            r"^\W*(?:(?:und|aber|ok|okay|hey|sag mal)\b\W*)*(?:ist|sind|war|waren|hat|hast|habe?n?|brenn(?:t|en)|"
            r"l(?:ä|ae)uft|laufen|spielt|steht|stehen|geht|gibt|wie|was|wer|wo|wann|warum|wieso|weshalb|welche[mnrs]?|"
            r"soll(?:en|te|ten)? (?:ich|wir))\b"
        ),
        colours={
            "rot": "red", "grün": "green", "gruen": "green", "blau": "blue", "gelb": "yellow", "orange": "orange",
            "lila": "purple", "violett": "violet", "pink": "pink", "rosa": "pink", "türkis": "turquoise", "tuerkis": "turquoise",
        },
        more_than_a_switch=(
            r"\b(?:(?:warm|kalt|neutral)?wei(?:ß|ss)|"
            r"farb\w*|bunt|blink\w*|flacker\w*|umschalt\w*|stufe|niedrig\w*|langsam\w*|"
            r"prozent|nur)\b|%"
        ),
        follow_up=frozenset({
            "an", "aus", "ein", "auf", "zu", "hoch", "runter", "rauf", "wieder", "doch", "und", "noch", "bitte", "mal",
            "es", "ihn", "sie", "das", "den", "die", "etwas", "bisschen", "wenig", "viel", "ganz", "stell", "stelle",
            "mach", "mache", "schalte", "schalt", "dreh", "drehe", "um", "lauter", "leiser", "heller", "dunkler",
            "wärmer", "waermer", "kälter", "kaelter", "kühler", "kuehler", "höher", "hoeher", "niedriger", "mehr",
            "weniger", "weiter", "prozent", "grad", "stopp", "stop", "pause",
        }),
        bare=frozenset({
            "ab", "jetzt", "sofort", "schnell", "nochmal", "nochmals", "einmal", "kannst", "du", "fahr", "fahre", "fahren",
            "einschalten", "ausschalten", "anschalten", "abschalten", "anmachen", "ausmachen", "aufmachen", "zumachen",
            "hochfahren", "runterfahren", "herunter", "öffne", "öffnen", "oeffne", "oeffnen", "schließ", "schließe",
            "schließen", "schliess", "schliesse", "schliessen", "dimm", "dimme", "dimmen", "hier", "dort", "ok", "okay", "ja",
            "jap", "genau", "gut", "schon", "halt", "eben", "einfach", "nun", "dann", "danke", "hey", "hallo", "gerne",
            "spielen", "abspielen", "stoppen", "anhalten", "so",
            "hi", "hello", "sorry", "thanks", "yeah", "yep",  # said in German too
        }),
    ),
    rooms=Rooms(
        words=(
            r"zimmer|küche|kueche|\bbad|toilette|\bwc\b|keller|garage|flur|diele|\bgang\b|treppe|dachboden|speicher|"
            r"garten|terrasse|balkon|veranda|stube|büro|buero|kammer|werkstatt|haus\b|geschoss|stockwerk|etage|"
            r"\boben\b|\bunten\b"
        ),
        before_room=r"im|in der|in dem|in|auf dem",
        kinds={
            "attic": r"dachboden",
            "balcony": r"balkon",
            "basement": r"keller",
            "bathroom": r"\bbad\b|badezimmer|gästebad|gaestebad|toilette|\bwc\b",
            "bedroom": r"schlafzimmer",
            "dining room": r"esszimmer",
            "garage": r"garage",
            "garden": r"garten",
            "guest room": r"gästezimmer|gaestezimmer",
            "hallway": r"flur|diele",
            "kids room": r"kinderzimmer",
            "kitchen": r"(?<!wasch)(?:küche|kueche)",
            "laundry": r"waschküche|waschkueche",
            "living room": r"wohnzimmer|stube",
            "office": r"büro|buero|arbeitszimmer",
            "terrace": r"terrasse|veranda",
        },
        kind_parts={
            "bathroom": r"\bbad|\bwc|\bklo\b|dusch",
            "bedroom": r"\bschlaf",
            "dining room": r"\bess(?!en)|essen\b|\bspeise",
            "guest room": r"\bgäste|\bgaeste",
            "hallway": r"eingang|treppe|vorraum|windfang|\bgang\b",
            "kids room": r"\bkinder|\bbaby",
            "laundry": r"\bwasch|hauswirtschaft",
            "living room": r"\bwohn",
            "office": r"\barbeits",
        },
        several=r"haus|geschoss|stockwerk|etage|wohnung|\b[eoud]g\b|anbau|\boben\b|\bunten\b",
        elsewhere=(
            r"\b(?:au(?:ß|ss)er\w*|ausgenommen|ausnahmen?|bis auf|(?:ü|ue)berall|sonst|andere\w*|"
            r"nur (?:in|im|bei|der|die|das|den|dem))\b"
        ),
    ),
    locks=Locks(
        # By prefix, as "geschlossen" (closed) shares the stem; and the mixed "geunlockt", "gelockt".
        unlocked=r"\b(?:auf|ent)(?:ge)?(?:schlie(?:ß|ss)|schloss|sperr|riegel)|\bgeunlock",
        locked=r"\b(?:ab|zu|ver)(?:ge)?(?:schlie(?:ß|ss)|schloss|sperr|riegel)|\bgelock",
        # The particle counts only at the sentence's end, so "auf" as a preposition inside it says nothing.
        split=r"\b(?:schlie(?:ß|ss)|schloss|sperr|riegel)\w*\b.*\b(?P<particle>ab|zu|auf)\b[\s,]*(?:bitte)?[\s.!?]*$",
        unlock_particles=frozenset({"auf"}),
    ),
    orders=Orders(
        imperative=(
            r"(?:mach|schalt|stell|dreh|fahr|schlie(?:ß|ss)|(?:ö|oe)ffn|sperr|(?:ver|ent)riegel|dimm|setz|lass|zieh|heb|"
            r"nimm|knips|stopp|spiel|start|erh(?:ö|oe)h|senk|reduzier|aktivier|deaktivier|regel|bring|leg|pausier)e?"
        ),
        polite=(
            r"\b(?!(?:ist|hast|bist|wei(?:ß|ss)t|warst|hattest|sollst|solltest|musst|darfst|siehst)\b)\w+st (?:du|mir|mal|bitte)\b|"
            r"\b(?:k(?:ö|oe)nntet?|w(?:ü|ue)rdet) ihr\b|\b(?:k(?:ö|oe)nnen|k(?:ö|oe)nnten|w(?:ü|ue)rden) sie\b|"
            r"\bich (?:will|m(?:ö|oe)chte|h(?:ä|ae)tte|brauche|mag)\b|\bsei so (?:nett|gut|lieb)\b"
        ),
        asks_or_tells=(
            r"ist|sind|war|waren|hat|habe?n?|hast|hatten?|wird|werden|wurden?|worden|soll(?:en|te[nst]*)?|muss|m(?:ü|ue)ssen|"
            r"darf|d(?:ü|ue)rfen|kann|k(?:ö|oe)nnen|k(?:ö|oe)nnten?|w(?:ü|ue)rden?|w(?:ä|ae)ren?|brenn(?:t|en)|l(?:ä|ae)uft|laufen|"
            r"spielt|steht|stehen|geht|gibt|wei(?:ß|ss)t?|ich|wie|was|wer|wo|wann|warum|wieso|weshalb|welche[mnrs]?|ob|"
            # A verb that opens a question, or follows the subject of a report.
            r"(?<![\w ])(?!licht\b)\w{3,}t (?:das|die|der|jemand|es|er|sich|man|noch|mein\w*|unser\w*)|"
            r"(?<![\w ])(?:das|die|der|mein\w*|unser\w*) \w+ (?!(?:jetzt|sofort|komplett|erst|echt)\b)\w{2,}t|"
            r"bleibt|bleiben|stand|standen|erinner\w*|denk\w*|vergiss|merk|"
            r"\w*ge(?:schlossen|(?:ö|oe)ffnet|macht|sperrt|schaltet|fahren)|offen|\w*riegelt|noch (?:an|aus|auf|zu)"
        ),
        condition=r"wenn|falls|sobald|solange|sofern|bevor|nachdem|au(?:ß|ss)er|im fall\w*",
        leave=(
            r"\blass\w*\b.*\b(?:an|aus|auf|zu|offen|geschlossen|so)\W*$|"
            r"\b(?:an|aus|auf|zu|offen|geschlossen)\s*(?:ge)?lassen\b"
        ),
        or_not=r"\boder(?: nicht)?\W*$|\b(?:an|auf|offen) oder (?:aus|zu|geschlossen)\b|\b(?:aus|zu) oder (?:an|auf|offen)\b",
        lasting=(
            r"merk\w*|notier\w*|denk\w*|immer|nie|niemals|ab (?:jetzt|sofort|heute)|zukunft|k(?:ü|ue)nftig|zuk(?:ü|ue)nftig|"
            r"grunds(?:ä|ae)tzlich|generell|jede\w*|mehr|morgens|abends|nachts|regel"
        ),
        not_so=r"\bnicht (?:mehr )?(?:ganz )?(?:so|zu)\b(?!\s*\d)",
        opening=r"ja|doch|ok|okay|bitte|hey|und|aber|also|dann|jetzt|so|komm|los",
        state_opens=r"ist|brennt|l(?:ä|ae)uft|steht",
        state=(
            r"an|aus|auf|zu|offen|geschlossen|(?:ab|auf)geschlossen|verschlossen|zugesperrt|oben|unten|"
            r"(?:ein|aus|an)geschaltet|brennt|l(?:ä|ae)uft"
        ),
        beside_state=frozenset({
            "es", "er", "sie", "der", "die", "das", "den", "dem", "im", "in", "am", "noch", "schon", "gerade", "eigentlich", "denn", "jetzt",
            "momentan", "aktuell", "auch", "hier", "bitte",
        }),
    ),
    directions=Directions(
        # A particle counts only at a clause's end or before a room: elsewhere, "an", "auf" and "zu" are other words.
        on=r"\b(?:ein|an)(?:schalt|mach)|\b(?:an|ein)\b\s*(?:bitte\s*)?(?:[,.!?]|$|i[mn]\b)",
        off=r"\b(?:aus|ab)(?:schalt|mach)|\baus\b\s*(?:bitte\s*)?(?:[,.!?]|$|i[mn]\b)",
        open=r"\b(?:öffne|oeffne|aufmach|hochfahr|hoch\b|rauf\b|ausfahr|raus\b|fahr\w*\b.*\baus\W*$)|\bauf\b\s*(?:bitte\s*)?(?:[,.!?]|$|i[mn]\b)",
        close=r"\b(?:schlie(?:ß|ss)|zumach|runterfahr|runter\b|herunter\b|einfahr|rein\b|fahr\w*\b.*\bein\W*$)|\bzu\b\s*(?:bitte\s*)?(?:[,.!?]|$|i[mn]\b)",
        mute=r"\bstumm|\blautlos|\bton\b.*\b(?:aus|ab|weg)|\bruhe\b|\bstille?\b",
        unmute=(
            r"\bstumm\w*\b.*\b(?:auf|aus|ab|weg|beend)|\b(?:beend|deaktivier|entfern)\w*\b.*\bstumm|\bentstumm|"
            r"\bnicht mehr stumm|\bton\b(?!.*\b(?:aus|ab|weg)).*\b(?:an|ein|wieder|zurück)"
        ),
    ),
    covers=Covers(
        doors=(
            r"garage|\btore?s?\b|(?:garten|hof|roll|schiebe|einfahrts?|haus|außen|aussen|scheunen)tor|t(?:ü|ue)re?n?\b|"
            r"einfahrt|pforte|schranke|fenster|\bluke|klappe\b"
        ),
        any_door=r"\b(?:tore?s?|t(?:ü|ue)re?n?|fenster)\b",
        shades=(
            r"rollo|roll?l?(?:a|ä|ae)den|jalousie|markise|vorhang|vorhänge|gardine|leinwand|beschattung|raffstore|"
            r"plissee|lamellen|abdeckung"
        ),
    ),
    lists=Lists(
        tick_off=r"\bab(?:ge)?hak|\bhak\w*\b.*\bab\b|\berledigt\b",
        delete=r"\b(?:lösch|entfern)",
        add=r"setze?|schreibe?|packe?|trag(?:e)?",
        need=r"wir brauchen|ich brauche",
        to_list=r"auf|zur|in",
        list_owners=r"die|meine|unsere|der|den",
        list=r"liste",
        item_articles=r"etwas|ein|eine|einen",
        is_on=r"ist|sind|steht|stehen|haben wir",
        still=r"noch",
        asked_articles=r"der|die|das",
        pronouns=frozenset({"es", "das"}),
    ),
    media=Media(
        play=r"spiele?|starte?|lege?|ich (?:will|möchte)",
        play_not=(
            r"^\W*(?:bitte )?(?:spiele?|starte?)(?: (?:bitte|mir|mal|jetzt))* nicht\b|\bnicht(?: mehr)?\W*$|"
            r"\bkein\w* (?:musik|lied\w*|songs?|radio)\b"
        ),
        play_end=r"auf|hören|anhören",
        play_last=r"(?:ab)?spielen|laufen lassen",
        filler=r"doch|mal|mir|uns",
        put_on=r"(?:mache?|schalte?|stelle?) (?P<name>.+) (?:an|ein)",
        kind_articles=r"die|das|den",
        kinds=r"playlist|album|lied|radiosender",
        by=r"von",
        anything=frozenset({"musik", "radio", "was", "etwas", "lieder", "irgendwas", "irgendwelche musik"}),
        skip_articles=r"das|den|dem|die",
        queue=r"nächste[mnrs]?|vorherige[mnrs]?|letzte[mnrs]?",
        again=r"nochmal|noch mal",
    ),
    lights=Lights(
        words=r"licht|leucht",
        of_the_room=r"licht|lichter|beleuchtung",
        generic=r"licht|lichter|lampe|lampen|leuchte|leuchten|beleuchtung",
        not_a_kind=frozenset({"die", "das", "alle", "den", "dem", "der", "meine", "unsere", "schalte", "mach", "dimme"}),
    ),
    numbers=Numbers(
        units={"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9},
        one="ein",  # alone also a verb's particle ("schalte ... ein")
        teens={"zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15, "sechzehn": 16,
               "siebzehn": 17, "achtzehn": 18, "neunzehn": 19},
        tens={"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60,
              "siebzig": 70, "achtzig": 80, "neunzig": 90, "hundert": 100},
        compound=r"\b(?P<unit>{units})und(?P<tens>{tens})\b",
    ),
    levels=Levels(
        higher=r"heller|lauter|wärmer|waermer|höher|hoeher|schneller",
        lower=r"dunkler|leiser|kälter|kaelter|kühler|kuehler|niedriger|langsamer",
        up=r"hoch|rauf|erhöhen?|erhoehen?",
        down=r"runter|herunter|senken?|reduzieren?|verringere|verringern|dimmen?|dimm",
        more=r"mehr|weniger|weiter|weiteren?|noch|nochmal|zusätzlich|zusaetzlich",
        at=r"auf",
        by=r"um",
        partly=r"bisschen|bissel|wenig|etwas|stück\w*|stueck\w*|spalt\w*|leicht|teilweise|halb\w*",
    ),
    timers=Timers(
        word=r"timer|eieruhr",
        filler=frozenset({
            "stell", "stelle", "stellen", "starte", "starten", "mach", "mache", "machen", "setz", "setze", "setzen",
            "kannst", "du", "mir", "uns", "bitte", "mal", "ein", "eine", "einen", "nen", "den", "der", "die",
            "auf", "für", "fuer", "von", "mit", "in", "über", "ueber",
        }),
        seconds=r"sekunden?|sek|s",
        minutes=r"minuten?|min",
        hours=r"stunden?|std|h",
        one=r"eine[rn]?|ein",
        half=r"(?:eine[rn]? )?halben?",
        one_and_a_half=r"anderthalb|eineinhalb|eine[rn]? und eine[rn]? halben?",
        joins=r"und",
        delay=r"in",
        for_a_while=r"für|fuer",
        other_times=(
            r"t(?:ä|ae)glich|st(?:ü|ue)ndlich|jede[nmrs]?|immer|dauerhaft|st(?:ä|ae)ndig|heute|morgens?|abends?|nachts?|"
            r"sp(?:ä|ae)ter|um \d+"
        ),
        unread=(
            r"\w*stunden?|\w*minuten?|\w*sekunden?|tage?n?|wochen?|monate?n?|momente?|augenblicke?|weile|gleich|bald|nachher|"
            r"demn(?:ä|ae)chst|irgendwann|nach|vor|uhr|(?:vor|nach)?mittags?|mitternacht|abend|vormittag|nachmittag|fr(?:ü|ue)hs?|"
            r"tags(?:ü|ue)ber|sonnen(?:auf|unter)gang|d(?:ä|ae)mmerung|werktags|wochentags|w(?:ö|oe)chentlich|monatlich|"
            r"regelm(?:ä|ae)(?:ß|ss)ig|dauernd|ab und zu|mehrmals|(?:zwei|drei|vier) ?mal|"
            r"(?:um|gegen|ab|in|punkt|halb|viertel) \d+|\d+:\d+"
        ),
        then=r"und|dann|danach|aber|oder|bevor|nachdem|bis",
        follows=r"und|dann|aber",
        after=r"nach",
        ending=frozenset({"wieder", "dann", "bitte"}),
    ),
    replies=Replies(
        speech={
            "read_state": "{name} ist {value}.",
            "read_climate": "{name} hat {current}, eingestellt auf {target}.",
            "read_weather": "{name}: {condition}, {temperature}.",
            "read_media": "{name} ist {state}: {playing}.",
            "playback_not_started": "Die Wiedergabe auf {player} konnte nicht gestartet werden.",
            "timer_done": "Der Timer ist abgelaufen.",
            "timer_done_named": "Der Timer {name} ist abgelaufen.",
            "timer_title": "Timer",
            "command_failed": "Der für {time} geplante Befehl für {target} hat nicht funktioniert.",
            "command_failed_untargeted": "Der für {time} geplante Befehl hat nicht funktioniert.",
            "command_failed_title": "Geplanter Befehl",
        },
        media_labels={"media_title": "Titel", "media_artist": "Interpret", "media_album_name": "Album"},
        decimal_comma=True,
    ),
    transliteration={"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"},
)
