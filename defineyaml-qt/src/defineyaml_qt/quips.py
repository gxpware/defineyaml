"""One-liners. Decoration only: the plain fact is always shown next to them, and the
"My manager is watching" theme shows none. Never about trial subjects, adverse events or
self-harm; never blaming the user (defineyaml-ui/CLAUDE.md §1 "Helpers").
"""

from __future__ import annotations

import random
from datetime import datetime

SAVED = (
    "Saved. One less regret.",
    "Saved. Git still knows what you did.",
    "Saved. The raccoon has filed it under 'food'.",
    "Saved. It's alive! IT'S ALIVE!",
    "Saved. Future you sends reluctant thanks.",
    "Saved. My precious.",
    "Saved. Somewhere, a validator just shivered.",
    "Saved. Hasta la vista, unsaved changes.",
    "Saved. Written in stone. Well, YAML.",
)
EXPORTED = (
    "define.xml has left the building.",
    "Exported. Released into the wild. Pray for it.",
    "Exported. Say hello to my little file.",
)
DELETED = (
    "Deleted. It's with the fishes now.",
    "Deleted. We shall not speak its name.",
    "Deleted. The raccoon got there first.",
)
RENAMED = (
    "Renamed. New identity, same crimes.",
    "Renamed. Witness protection complete.",
)
STARTS = (
    "Regulatory metadata, handled by nocturnal animals.",
    "Because Excel has caused enough suffering.",
    "Abandon all spreadsheets, ye who enter here.",
    "I'll be back, said every define.xml ever submitted.",
    "Life is short. Define-XML is not.",
    "No spreadsheets were harmed. They had it coming.",
)
WEEKEND = (
    "It's the weekend. The dataset will still be broken on Monday.",
    "Working on a weekend. The raccoon respects that. The badger is calling HR.",
    "All work and no play makes Jack a dull boy.",
)
CLEAN = (
    ("🦝", "Flawless. Suspicious."),
    ("🦝", "Zero errors. Pics or it didn't happen. Oh. There they are."),
    ("🦡", "I found nothing. I'll be in my burrow, questioning my purpose."),
)
WARNINGS = (
    ("🦝", "Not great, not terrible."),
    ("🦝", "It'll hold. Probably. Don't touch it."),
    ("🦡", "I'm not angry. I'm just disappointed."),
)
ERRORS = (
    ("🦡", "You shall not submit!"),
    ("🦡", "Houston, we have several problems."),
    ("🦝", "I've seen cleaner dumpsters."),
    ("🦡", "You're gonna need a bigger lint roller."),
)
INFERNO = (
    ("🔥", "This is fine."),
    ("🔥", "I love the smell of XSD errors in the morning."),
)
MANY_ERRORS = 20


def verdict(errors: int, warnings: int) -> tuple[str, str]:
    """(emoji, line) for a check's totals."""
    if errors >= MANY_ERRORS:
        return random.choice(INFERNO)
    if errors:
        return random.choice(ERRORS)
    return random.choice(WARNINGS if warnings else CLEAN)


def greeting(now: datetime | None = None) -> str:
    """A line for the overview; the clock is a rich source of regret."""
    now = now or datetime.now()
    if now.weekday() >= 5:
        return random.choice(WEEKEND)
    if now.weekday() == 4 and now.hour >= 15:
        return "Friday afternoon. Changing metadata now is how horror films start."
    if now.hour < 6:
        return f"It's {now:%H:%M}. Only raccoons and statisticians are awake."
    if now.hour >= 20:
        return f"It's {now:%H:%M}. The trash can wait. Apparently you can't."
    if now.weekday() == 0:
        return "Monday. Let's pretend we remember what we were doing."
    return random.choice(STARTS)
