"""Machine-wide preferences, and the rules the Help / About texts keep."""

from __future__ import annotations

import json
import re

import pytest

from defineyaml.html_render import DEFAULT_STYLESHEET
from defineyaml_editor import config, manual, preferences

EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u231a-\u23ff]")


@pytest.fixture(autouse=True)
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "home" / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    return path


def test_defaults_without_a_file():
    assert preferences.get() == {
        "stylesheet": DEFAULT_STYLESHEET,
        "appearance": "system",
    }


def test_an_update_keeps_the_rest_of_the_file(config_file, tmp_path):
    config.remember_tree(tmp_path)
    recent = json.loads(config_file.read_text())["recent_trees"]
    preferences.update({"appearance": "dark"})
    assert preferences.update({"stylesheet": "define2-1"}) == {
        "stylesheet": "define2-1",
        "appearance": "dark",
    }
    config.remember_tree(tmp_path)
    assert preferences.get()["stylesheet"] == "define2-1"
    assert json.loads(config_file.read_text())["recent_trees"] == recent


@pytest.mark.parametrize(
    "bad", [{"stylesheet": "../x"}, {"appearance": ["dark"]}, {"font": "Comic Sans"}]
)
def test_an_invalid_update_changes_nothing(config_file, bad):
    with pytest.raises(ValueError, match=r"preference|can't be"):
        preferences.update({"appearance": "dark", **bad})
    assert not config_file.exists()


@pytest.mark.parametrize(
    "text",
    ["", "[]", '{"preferences": 3}', '{"preferences": {"stylesheet": ["gone"]}}'],
)
def test_a_damaged_file_reads_as_defaults(config_file, text):
    config_file.parent.mkdir()
    config_file.write_text(text)
    assert preferences.get()["stylesheet"] == DEFAULT_STYLESHEET
    assert preferences.update({"appearance": "light"})["appearance"] == "light"


def _entries(data):
    return [
        e
        for group in (*(s["entries"] for s in data["sections"]), data["about"]["facts"])
        for e in group
    ]


@pytest.mark.parametrize("front", ["web", "desktop"])
def test_plain_has_every_fact_and_no_joke(front):
    fun, plain = manual.manual(front), manual.manual(front, plain=True)
    assert [(e["title"], e["fact"]) for e in _entries(plain)] == [
        (e["title"], e["fact"]) for e in _entries(fun)
    ]
    assert not EMOJI.search(json.dumps(plain, ensure_ascii=False))
    assert not any(e["joke"] for e in _entries(plain))
    about = plain["about"]
    assert not (about["jokes"] or about["staff"] or about["taglines"])
    text = json.dumps(plain).lower()
    assert "raccoon" not in text and "badger" not in text


@pytest.mark.parametrize("front", ["web", "desktop"])
def test_every_entry_is_complete(front):
    data = manual.manual(front)
    entries = _entries(data)
    assert all(e["title"] and e["fact"] and e["joke"] for e in entries)
    assert not [e for e in entries if "{" in e["fact"]]
    assert {s["id"] for s in data["sections"]} == {"start", "trouble", "glossary"}


def test_the_voice():
    data = manual.manual("web")
    jokes = [e["joke"] for e in _entries(data)]
    jokes += [j["text"] for j in data["about"]["jokes"]]
    jokes += [s["note"] for s in data["about"]["staff"]]
    assert len(jokes) == len(set(jokes))
    # defineyaml-ui/CLAUDE.md §1 "Helpers"
    banned = r"\b(subjects?|patients?|adverse|placebo|suicid\w*|self-harm|you idiot)\b"
    assert not [j for j in jokes if re.search(banned, j, re.IGNORECASE)]
    faces = {j["face"] for j in data["about"]["jokes"]}
    assert faces == {"🦡", "🦝"} == {s["face"] for s in data["about"]["staff"]}
