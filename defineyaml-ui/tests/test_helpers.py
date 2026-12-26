"""Helper tips: texts and conditions (`defineyaml_editor.helpers`) and their route."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from defineyaml import tree
from defineyaml_editor.helpers import (
    BADGER,
    DESKTOP_WORDS,
    GENERAL,
    MAX_TEXT,
    RACCOON,
    Tip,
    _desktop,
    desktop_tips_for,
    tips_for,
)
from defineyaml_ui.server import create_app

KINDS = [*tree.KIND_SPECS, "overview"]

# (kind, data with the fault, data without it, id of the situational tip)
CONDITIONS = [
    ("study", {"study": {}}, {"study": {"description": "d"}}, "description"),
    ("standards", {"standards": []}, {"standards": [{}]}, "empty"),
    ("documents", {}, {"documents": [{}]}, "empty"),
    ("datasets", {"variables": []}, {"variables": [{}]}, "empty"),
    (
        "datasets",
        {"variables": [{"name": "A"}]},
        {"variables": [{"label": "a"}]},
        "label",
    ),
    (
        "datasets",
        {"variables": [{"origin": {"type": "Derived"}}]},
        {"variables": [{"origin": {"type": "Derived"}, "method": "m"}]},
        "method",
    ),
    ("datasets", {"variables": [{}]}, {"variables": [{"valuelist": "v"}]}, "origin"),
    ("datasets", {"variables": [{}]}, {"variables": [{}], "keys": ["A"]}, "keys"),
    ("codelists", {"terms": []}, {"external": {"dictionary": "M"}}, "empty"),
    ("codelists", {"terms": [{"decode": "d"}, {}]}, {"terms": [{}, {}]}, "decode"),
    ("codelists", {"linked_to": "X"}, {"terms": [{}]}, "linked"),
    ("methods", {}, {"description": "d"}, "description"),
    ("comments", {"description": " "}, {"documents": [{}]}, "empty"),
    ("whereclauses", {}, {"conditions": [{}]}, "empty"),
    (
        "whereclauses",
        {"conditions": [{"variable": "A.X"}, {"variable": "B.Y"}]},
        {"conditions": [{"variable": "A.X"}, {"variable": "A.Y"}]},
        "join",
    ),
    ("valuelists", {}, {"entries": [{"where": "w"}]}, "empty"),
    ("valuelists", {"entries": [{}]}, {"entries": [{"where": "w"}]}, "where"),
    ("analysis_results", {}, {"results": [{}]}, "empty"),
    (
        "analysis_results",
        {"results": [{"datasets": [{"dataset": "A"}, {"dataset": "B"}]}]},
        {"results": [{"datasets": [{"dataset": "A"}]}]},
        "join",
    ),
]


def _ids(context):
    return [t.id for t in tips_for(context)]


def _everything() -> list[Tip]:
    """Every tip any context here can produce."""
    out = [t for tips in GENERAL.values() for t in tips]
    for kind, bad, _good, _key in CONDITIONS:
        out += tips_for({"kind": kind, "data": bad})
    for kind in KINDS:
        out += tips_for(
            {
                "kind": kind,
                "new": True,
                "unused": True,
                "findings": {"errors": 1},
                "check": {"stale": True, "errors": 12345, "warnings": 12345},
                "counts": {},
                "unused_total": 12345,
            }
        )
        out += tips_for({"kind": kind, "dirty": True})
    long = {"name": "V" * 200, "origin": {"type": "Derived"}}
    out += tips_for({"kind": "datasets", "data": {"variables": [long] * 1000}})
    out += tips_for(
        {"kind": "codelists", "data": {"terms": [{"decode": "d"}] * 999 + [{}]}}
    )
    for check in (
        {"build_error": True},
        {"errors": 1},
        {"xsd_available": False},
        {"warnings": 12345},
        {},
    ):
        out += tips_for({"kind": "check", "check": check})
    return out


def test_every_kind_has_general_tips():
    assert set(GENERAL) == set(KINDS)
    for kind in KINDS:
        assert 3 <= len(GENERAL[kind]) <= 5, kind
        assert tips_for({"kind": kind})


def test_all_tips_are_short_sourced_and_from_the_two_characters():
    tips = _everything()
    for t in tips:
        assert len(t.text) <= MAX_TEXT, (t.id, len(t.text), t.text)
        assert t.who in (BADGER, RACCOON)
        assert t.source.strip(), t.id
    # One id, one speaker and source (counts in the text may differ).
    by_id = {}
    for t in tips:
        assert by_id.setdefault(t.id, (t.who, t.source)) == (t.who, t.source), t.id
    for kind in KINDS:
        ids = _ids(
            {
                "kind": kind,
                "new": True,
                "unused": True,
                "findings": {"errors": 1},
                "check": {"stale": True, "errors": 1},
                "counts": {},
                "unused_total": 1,
                "data": {},
            }
        )
        assert len(ids) == len(set(ids)), ids


def test_desktop_tips_name_desktop_controls():
    tips = _everything()
    texts = " ".join(t.text for t in tips)
    for web, _ in DESKTOP_WORDS:
        assert web in texts, web  # a reworded tip needs its desktop words again
    for tip in tips:
        text = _desktop(tip.text)
        assert len(text) <= MAX_TEXT, (tip.id, len(text), text)
        for only_web in (
            "⤢",
            "✎",
            "⋯",
            "⌘",
            "Switch…",
            "Problems panel",
            "amber",
            "+ ",
        ):
            assert only_web not in text, text
    context = {"kind": "datasets", "data": {}}
    assert [t.id for t in desktop_tips_for(context)] == _ids(context)


def test_tips_are_frozen():
    with pytest.raises(FrozenInstanceError):
        GENERAL["study"][0].text = "x"


@pytest.mark.parametrize(("kind", "bad", "good", "key"), CONDITIONS)
def test_situational_tip_on_and_off(kind, bad, good, key):
    tip_id = f"{kind}-now-{key}"
    assert tip_id in _ids({"kind": kind, "data": bad})
    assert tip_id not in _ids({"kind": kind, "data": good})


@pytest.mark.parametrize(
    ("fact", "key"),
    [
        ({"dirty": True}, "dirty"),
        ({"new": True}, "new"),
        ({"unused": True}, "unused"),
        ({"findings": {"warnings": 1}}, "findings"),
        ({"check": {"stale": True}}, "stale"),
    ],
)
def test_facts_switch_tips_on_and_put_them_first(fact, key):
    base = {"kind": "codelists", "data": {"terms": [{}]}}
    assert not any("-now-" in i for i in _ids(base))
    assert _ids({**base, **fact})[0] == f"codelists-now-{key}"


def test_overview_situations():
    ids = _ids(
        {
            "kind": "overview",
            "counts": {"datasets": 0},
            "unused_total": 2,
            "check": {"errors": 1},
        }
    )
    assert ids[:3] == [
        "overview-now-empty",
        "overview-now-last-check",
        "overview-now-unused",
    ]
    quiet = _ids({"kind": "overview", "counts": {"datasets": 5}, "check": {}})
    assert quiet == [t.id for t in GENERAL["overview"]]


@pytest.mark.parametrize(
    ("check", "key", "who"),
    [
        ({"build_error": True, "errors": 1}, "build", BADGER),
        ({"errors": 2}, "errors", BADGER),
        ({"warnings": 2}, "warnings", RACCOON),
        ({"xsd_available": False}, "no-xsd", RACCOON),
        ({"xsd_available": True}, "clean", RACCOON),
    ],
)
def test_check_line(check, key, who):
    (tip,) = tips_for({"kind": "check", "check": check})
    assert (tip.id, tip.who) == (f"check-{key}", who)


@pytest.mark.parametrize(
    "junk",
    [None, 7, "x", [], [None], [1, "a"], {}, {"a": None}, True],
)
def test_bad_object_data_never_raises(junk):
    fields = [
        "study",
        "standards",
        "documents",
        "variables",
        "keys",
        "terms",
        "external",
        "linked_to",
        "description",
        "conditions",
        "comment",
        "entries",
        "results",
    ]
    for kind in [*KINDS, "check", "nonsense", junk]:
        tips_for({"kind": kind, "data": junk, "check": junk, "findings": junk})
        for field in fields:
            tips_for({"kind": kind, "data": {field: junk}, "counts": junk})
            tips_for(
                {
                    "kind": kind,
                    "data": {
                        field: [
                            {
                                f: junk
                                for f in (
                                    "name",
                                    "label",
                                    "origin",
                                    "variable",
                                    "datasets",
                                    "dataset",
                                    "decode",
                                    "where",
                                )
                            }
                        ]
                    },
                }
            )
    tips_for(junk)


def test_route_returns_tips_and_writes_nothing(tmp_path):
    app = create_app(tmp_path)
    route = next(r for r in app.routes if getattr(r, "path", None) == "/api/helpers")
    assert route.methods == {"POST"}
    tips = route.endpoint({"kind": "datasets", "data": {"variables": []}})["tips"]
    assert tips[0]["id"] == "datasets-now-empty"
    assert set(tips[0]) == {"id", "who", "text", "context", "source"}
    assert list(tmp_path.iterdir()) == []
