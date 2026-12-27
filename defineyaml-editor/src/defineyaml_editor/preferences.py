"""What the user prefers on this machine, for every tree: kept in config.json next to the
recent trees, so both editors agree. Per-tree switches (autosave, helpers) are in state.py.

A value that is no longer valid (a stylesheet that was removed) reads as the default and
is left in the file.
"""

from __future__ import annotations

from defineyaml.html_render import DEFAULT_STYLESHEET, available_stylesheets

from . import config

APPEARANCES = ("system", "light", "dark")  # the web editor's; the desktop has themes


def _options() -> dict[str, tuple[str, ...]]:
    """Allowed values per preference, the default first."""
    sheets = available_stylesheets()
    return {
        "stylesheet": (
            DEFAULT_STYLESHEET,
            *(s for s in sheets if s != DEFAULT_STYLESHEET),
        ),
        "appearance": APPEARANCES,
    }


def get() -> dict[str, str]:
    saved = config.load().get("preferences")
    saved = saved if isinstance(saved, dict) else {}
    return {
        name: saved[name] if saved.get(name) in allowed else allowed[0]
        for name, allowed in _options().items()
    }


def update(changes: dict) -> dict[str, str]:
    """Save `changes` and return all preferences. ValueError changes nothing."""
    options = _options()
    for name, value in changes.items():
        if name not in options:
            raise ValueError(f"unknown preference: {name!r}")
        if value not in options[name]:
            raise ValueError(f"{name} can't be {value!r}")
    data = config.load()
    saved = data.get("preferences")
    data["preferences"] = {**(saved if isinstance(saved, dict) else {}), **changes}
    config.save(data)
    return get()
