"""Which lorebook entries are sex content, judged by their trigger words alone.

The export-time NSFW filter (`aspect.cards.lorebook_filter.without`, switched on
from `/lore`) drops every entry this module flags. It is a blast filter, not a
classifier: the point is that a downloaded card's book is overwhelmingly lore,
not that every explicit entry goes or that no innocent one does. The list is
fixed here on purpose -- it is a measured finding, not a user setting.

TRIGGERS ONLY
An entry is judged by its `keys` and `secondary_keys`, never its content or
comment. The trigger is what decides when an entry fires, and an entry whose
trigger is "pussy" is there for one reason; prose mentions are far too broad.

SECONDARY KEYS COUNT
The big NSFW books gate each entry on a position or kink name as its primary
key ("the full nelson position", "pet play") with `["sex", "fuck"]` as the
secondary keys. On the production archive (2026-12-11, 4,633 cards) primary keys
alone catch 44% of the entries in the books Matt had switched off as NSFW; with
secondary keys, 69%, for almost no extra hits anywhere else. The one exception
is a NOT logic (`selectiveLogic` 1 or 2): there a secondary key means "do not
fire when this appears", which says nothing about the entry being explicit.

WHY THESE WORDS AND NOT OTHERS
Measured on the same archive, outside the switched-off books: the list below
flags 517 entries on 130 cards, with 11 known false positives -- single stray
keys in long key lists (a 157-key slop-phrase list keyed `arousal`, a dorm room
keyed `vibrator`). The words left out are the ones that cost real lore:
  - `slut`, `whore` -- character entries keyed on insults ("Mei", on ~40 cards
    through one school book) and western saloons.
  - `cowgirl` -- a "Cowgirl Milk Cartel" faction and beastfolk species lists;
    `reverse cowgirl` is kept.
  - `porn`, `nudes`, `naked`, `tits`, `semen` -- character backstories, social
    media, a medical history, appearance entries.
  - `fuck*` beyond fuck/fucks/fucked/fucking -- "fuckboy", "fucker" in lore.
  - kiss, lick, suck, tongue, body, bed, heat, collar, daddy, virgin... --
    nowhere near safe enough to blast on.
Whole-key matching (the key IS the term) was measured too: 3 false positives but
50% recall. Not worth it. Before changing the list, re-measure: the false
positives come from words that look obviously explicit.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any
from typing import Final

# Whole words, case-insensitive, anywhere in a key: keys are often phrases
# ("fuck me", "suck my cock"), and the plural and tense variants are spelled out
# rather than stemmed so `anal` never reaches "analysis".
TERMS: Final = (
    r"sex|sexual|sexually",
    r"fuck|fucks|fucked|fucking",
    r"cocks?|pussy|pussies|cunts?|clit|clitoris|clitoral|vaginas?|vaginal|penis|penises",
    r"nipples?|boobs?|titty|titties|anal|erections?",
    r"cum|cums|cumming|cumshots?|creampies?|orgasms?|orgasmic|orgasming|sperm|ejaculat\w*|squirting",
    r"blowjobs?|handjobs?|titjobs?|footjobs?|rimjobs?|thighjobs?|deepthroat\w*|fingering|masturbat\w*",
    r"horny|aroused|arousal|lewd|nsfw|nude|nudity|erotica?|hentai|ahegao",
    r"gangbangs?|orgy|orgies|threesomes?|foursomes?|impregnat\w*|cucks?|cuckold\w*|cuckquean",
    r"bdsm|bondage|kinks?|kinky|fetish|fetishes|dildos?|vibrators?|butt[ -]?plugs?",
    r"missionary|doggy[ -]?style|reverse cowgirl",
)

_TRIGGER_RE: Final = re.compile(r"(?<!\w)(?:" + "|".join(TERMS) + r")(?!\w)", re.IGNORECASE)

# Goes into a filtered download's ETag: a changed list changes what a card
# exports as while the file on disk stays the same.
FINGERPRINT: Final = hashlib.sha1(_TRIGGER_RE.pattern.encode()).hexdigest()[:8]

# SillyTavern's `selectiveLogic`: 0 AND ANY, 1 NOT ALL, 2 NOT ANY, 3 AND ALL.
_NOT_LOGIC: Final = frozenset({1, 2})


def _strings(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def is_nsfw(entry: Any) -> bool:
    """Whether any of this entry's trigger words is on the list."""
    if not isinstance(entry, dict):
        return False
    keys = _strings(entry.get("keys"))
    extensions = entry.get("extensions")
    logic = extensions.get("selectiveLogic") if isinstance(extensions, dict) else None
    if logic not in _NOT_LOGIC:
        keys += _strings(entry.get("secondary_keys"))
    return any(_TRIGGER_RE.search(key) for key in keys)


def nsfw_indices(data: dict[str, Any]) -> tuple[int, ...]:
    """Positions of the flagged entries in the card's embedded book."""
    book = data.get("character_book")
    entries = book.get("entries") if isinstance(book, dict) else None
    if not isinstance(entries, list):
        return ()
    return tuple(i for i, entry in enumerate(entries) if is_nsfw(entry))
