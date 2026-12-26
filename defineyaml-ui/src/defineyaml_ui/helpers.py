"""The "helpers": a badger (explains a rule) and a raccoon (points at mess and next steps).

UI-independent: no web imports, so another front end can reuse the texts. `tips_for` is
pure - the caller supplies what it already knows about the open object. Every tip names
the repo document its claim comes from (`source`); add none without one. Rules and why:
defineyaml-ui/CLAUDE.md §1 "Helpers".

Context keys, all optional and tolerant of wrong types:
  kind      "overview", "check" or one of the ten object kinds
  data      the object as the editor holds it
  dirty     unsaved changes (and no autosave to take care of them)
  new       not yet written to disk
  unused    nothing references this object
  findings  {"errors", "warnings"} the last check reported on this object
  check     {"errors", "warnings", "stale", "build_error", "xsd_available"} or None
  counts    overview: {kind: number of objects}
  unused_total  overview: number of unused objects
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

MAX_TEXT = 160
BADGER, RACCOON = "badger", "raccoon"


@dataclass(frozen=True)
class Tip:
    id: str
    who: str  # BADGER | RACCOON
    text: str
    context: str  # the kind it belongs to, or "check"
    source: str


def _general(context: str, *rows: tuple[str, str, str]) -> tuple[Tip, ...]:
    return tuple(
        Tip(f"{context}-{n}", who, text, context, source)
        for n, (who, text, source) in enumerate(rows, 1)
    )


_SPEC = "DEFINEXML.md §3"

GENERAL: dict[str, tuple[Tip, ...]] = {
    "overview": _general(
        "overview",
        (
            BADGER,
            "One small YAML file per object, referring to each other by name. OIDs? Where we're going, we don't need OIDs. The build makes them.",
            "XMLYAML.md §4",
        ),
        (
            BADGER,
            "Check saves, then lists build, schema and lint findings, each linking to its object. It never re-runs on its own. Neither will your youth.",
            "UI.md 'Checking and output'",
        ),
        (
            BADGER,
            "YAML comments never reach define.xml. Write down the why for whoever inherits this after you burn out. It may be you.",
            "XMLYAML.md intro",
        ),
        (
            RACCOON,
            "Ctrl/⌘+K or / filters the sidebar, Enter opens the first match. More time to stare into the abyss. Or the bin.",
            "UI.md 'Basics'",
        ),
    ),
    "study": _general(
        "study",
        (
            BADGER,
            "Define version must be 2.1.n (spec §5.3.5). `define init` fills in 2.1.0. Hope is not a version number.",
            f"{_SPEC}; CLI.md `define init`",
        ),
        (
            BADGER,
            "A study description is required (spec §5.3.4.3). Lint warns until there is one. 'Abandon all hope' is taken, by the SAP.",
            _SPEC,
        ),
        (
            BADGER,
            "Context is Submission by default. Other turns off the submission-only rules (spec §4.9). The rest follow you to the grave.",
            "XMLYAML.md §10; CLI.md `define lint`",
        ),
        (
            BADGER,
            "A blank creation date is filled by the build: the last git commit touching the tree, else the newest YAML file time. Git knows what you did last summer.",
            "CLI.md `define init`",
        ),
        (
            BADGER,
            "The as-of date must not be later than the creation date (ODM §3.1). For that you'd need a DeLorean, and nobody has validated one.",
            _SPEC,
        ),
    ),
    "standards": _general(
        "standards",
        (
            BADGER,
            "SDTM, SEND and ADaM datasets name an IG standard or are marked non-standard, never both (spec §5.3.11). There can be only one.",
            _SPEC,
        ),
        (
            BADGER,
            "Every codelist except an external one names a CT standard or is marked non-standard (spec §5.3.13). Pick a side. We're all doomed anyway.",
            _SPEC,
        ),
        (
            BADGER,
            "A CT standard has a publishing set; other standard types don't (spec §5.3.6.1). I don't make the rules. I just feed on them.",
            _SPEC,
        ),
        (
            BADGER,
            "SDTM and ADaM CT are both called CDISC/NCI, because naming things is hard. Add the publishing set or version: `CDISC/NCI ADaM`.",
            "XMLYAML.md §4 'Standards'",
        ),
        (
            RACCOON,
            "Give a standard a file from your standards folder, and + can build datasets and codelists from it. Typing them by hand is also an option. So is despair.",
            "UI.md 'Standards & CT'",
        ),
    ),
    "documents": _general(
        "documents",
        (
            BADGER,
            "A document reference can point at page numbers, PDF bookmark names or a page range. 'Somewhere in there' is how people go missing.",
            "XMLYAML.md §11",
        ),
        (
            BADGER,
            "A Collected origin from the Investigator or Subject needs a page reference into the aCRF (spec §5.3.7.1.1). Show me the page!",
            _SPEC,
        ),
        (
            BADGER,
            "The annotated CRF and supplemental document lists become def:AnnotatedCRF and def:SupplementalDoc. Every document gets a grave with its name on it.",
            "XMLYAML.md §10",
        ),
        (
            RACCOON,
            "Rename a saved entry with its ✎ and the references across the tree follow. Do it by hand and they will find you. They have a very particular set of skills.",
            "UI.md 'Editing'",
        ),
    ),
    "datasets": _general(
        "datasets",
        (
            BADGER,
            "Keys name this dataset's own variables, in key order. Unknown names fail the build. You shall not pass!",
            f"XMLYAML.md §5; {_SPEC}",
        ),
        (
            BADGER,
            "Text, integer and float need a Length; other types take none. Float also demands Significant Digits (spec §5.3.12). Float has never known joy.",
            _SPEC,
        ),
        (
            BADGER,
            "A date or time variable cannot use a codelist (spec §4.4). Time can't be enumerated. It just runs out.",
            _SPEC,
        ),
        (
            BADGER,
            "same_as: DATASET.VARIABLE reuses another dataset's definition; Mandatory, Method and Role stay this one's own. It's alive! And nobody asked an ethics board.",
            "XMLYAML.md §6",
        ),
        (
            RACCOON,
            "⤢ opens one variable as a full form, and Alt+↑/↓ steps through the rest. No epitaph has ever read 'scrolled sideways, no regrets'.",
            "UI.md 'Editing'",
        ),
    ),
    "codelists": _general(
        "codelists",
        (
            BADGER,
            "Every term has a Decode or none does. Do or do not, there is no 'some'. External dictionaries are a third kind, with no terms at all.",
            "XMLYAML.md §9",
        ),
        (
            BADGER,
            "Codes are case-sensitive and unique within a list. PA is not Pa. Friendships have ended over less.",
            "XMLYAML.md §9",
        ),
        (
            BADGER,
            "Rank is a value's significance, not display order: all terms or none, each rank once (spec §5.3.13). Some terms are more equal than others.",
            _SPEC,
        ),
        (
            BADGER,
            "A codelist's data type must match the variables that use it (ODM §3.1.1.3.6.5). Opposites attract, then the lawyers come.",
            _SPEC,
        ),
        (
            RACCOON,
            "Link paired lists such as LBTESTCD and LBTEST, and keep one copy of the values. Keep two and, like Highlanders, one must die.",
            "XMLYAML.md §9 'Linked codelists'",
        ),
    ),
    "methods": _general(
        "methods",
        (
            BADGER,
            "A method must have a description (spec §5.3.14). Readers that can't run the code fall back to it. 'See code' is less a description than a last will.",
            f"{_SPEC}; XMLYAML.md §8",
        ),
        (
            BADGER,
            "Method type is Computation or Imputation (spec §5.3.14). One does the maths. The other makes it up, but with a protocol.",
            _SPEC,
        ),
        (
            BADGER,
            "Each code expression needs a context such as SAS 9.4 or R. Lint warns when two share one: this method ain't big enough for the both of them.",
            "XMLYAML.md §8",
        ),
        (
            BADGER,
            "A variable with a Derived origin must name a method (spec §5.3.9.2). 'The Ouija board said so' is a source, not a method.",
            _SPEC,
        ),
    ),
    "comments": _general(
        "comments",
        (
            BADGER,
            "A comment needs text or a document (spec §5.3.15). Unlike a YAML # comment, this one reaches define.xml. Anything you say can and will be reviewed.",
            f"{_SPEC}; XMLYAML.md intro",
        ),
        (
            BADGER,
            "A where clause over several datasets needs a comment explaining the join (spec §5.3.10). The last person who understood it has left the company.",
            _SPEC,
        ),
        (
            BADGER,
            "A dataset marked as having no data needs a comment (spec §5.3.11). When you gaze into the void, the void wants it in writing.",
            _SPEC,
        ),
        (
            BADGER,
            "A comment's OID comes from its file path, not from whoever uses it. It belongs to no one and will outlive you all.",
            "XMLYAML.md §4",
        ),
    ),
    "whereclauses": _general(
        "whereclauses",
        (
            BADGER,
            "Several values need IN or NOTIN; EQ takes exactly one (ODM §3.1.1.3.6.4). EQ mates for life, then waits for death.",
            _SPEC,
        ),
        (
            BADGER,
            "Conditions in one clause are ANDed. For OR, give a value-list entry several alternatives (spec §4.5.1). Do it, or else. See what I did there?",
            f"{_SPEC}; XMLYAML.md §6",
        ),
        (
            BADGER,
            "Conditions across datasets need a join comment, unless one dataset holds all the variables (spec §5.3.10). One to rule them all, and in the darkness bind them.",
            _SPEC,
        ),
        (
            RACCOON,
            "A value outside the codelist shows amber. Codes are case-sensitive, so check the capitals before you blame the raccoon. The last one who did was never found.",
            "UI.md 'Where clause builder'",
        ),
    ),
    "valuelists": _general(
        "valuelists",
        (
            BADGER,
            "Every value-list entry needs a where clause saying when it applies (spec §5.3.9.2.1). 'Until death do us part' is not a condition.",
            _SPEC,
        ),
        (
            BADGER,
            "A value's Length is at most the parent variable's (spec §4.5). No child may outgrow its parent. Every family dinner, basically.",
            _SPEC,
        ),
        (
            BADGER,
            "If every value has an origin, the parent variable should have none (spec §5.3.12.3). Batman's parents would understand.",
            _SPEC,
        ),
        (
            BADGER,
            "An SDTM supplemental qualifiers dataset needs a value list describing QVAL (spec §5.3.9). SUPPQUAL: where variables go when nobody loves them.",
            _SPEC,
        ),
    ),
    "analysis_results": _general(
        "analysis_results",
        (
            BADGER,
            "Each result needs at least one analysis variable in one of its datasets (ARM §5.3.7.2). Analysing nothing is a consultancy's job.",
            _SPEC,
        ),
        (
            BADGER,
            "A result using more than one dataset needs a join comment (ARM §5.3.6). Like couples therapy, but with a paper trail for the divorce.",
            _SPEC,
        ),
        (
            BADGER,
            "Reason and Purpose suggest the ARM values, but sponsor text is schema-valid too. The schema doesn't judge. I do.",
            "DEFINEXML.md §2; UI.md 'Analysis results'",
        ),
        (
            BADGER,
            "Programming code can be inline, a program document, both, or just the context naming the language. Blood on parchment is not modelled. Yet.",
            "XMLYAML.md §8",
        ),
    ),
}


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _dicts(value: Any) -> list[dict]:
    return [v for v in _list(value) if isinstance(v, dict)]


def _count(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _n(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else plural or word + 's'}"


def _short(value: Any, limit: int = 24) -> str:
    text = str(value or "?")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _named(rows: list[dict]) -> str:
    """ "3 variables (first: AGE)" for the variables a tip is about."""
    return f"{_n(len(rows), 'variable')} (first: {_short(rows[0].get('name'))})"


def _origins(variable: dict) -> list[dict]:
    origin = variable.get("origin")
    return _dicts(origin if isinstance(origin, list) else [origin])


def _situation(context: str, key: str, who: str, text: str, source: str) -> Tip:
    return Tip(f"{context}-now-{key}", who, text, context, source)


def _dataset_tips(data: dict) -> list[Tip]:
    def tip(key, text, source, who=RACCOON):
        return _situation("datasets", key, who, text, source)

    variables = _dicts(data.get("variables"))
    if not variables:
        return [
            tip(
                "empty",
                "No variables yet. So peaceful. Like a cemetery. Fill it by hand, or with + Add variable(s) from standards when one is attached.",
                "UI.md 'Standards & CT'",
            )
        ]
    out = []
    unlabelled = [v for v in variables if _blank(v.get("label"))]
    if unlabelled:
        out.append(
            tip(
                "label",
                f"No label on {_named(unlabelled)}. Variables are expected to have one (spec §5.3.9.1). Even the morgue uses tags.",
                _SPEC,
            )
        )
    # same_as: borrows another ItemDef, and a value list may carry the origins.
    own = [v for v in variables if not v.get("same_as")]
    underived = [
        v
        for v in own
        if not v.get("method") and any(o.get("type") == "Derived" for o in _origins(v))
    ]
    if underived:
        out.append(
            tip(
                "method",
                f"Derived but no method: {_named(underived)}. Derived how, black magic? Lint calls that an error (spec §5.3.9.2).",
                _SPEC,
            )
        )
    no_origin = [v for v in own if not v.get("valuelist") and not _origins(v)]
    if no_origin:
        out.append(
            tip(
                "origin",
                f"No origin on {_named(no_origin)}. Even villains get an origin story; a submission needs one per variable or value (spec §5.3.12.3).",
                _SPEC,
            )
        )
    if not _list(data.get("keys")):
        out.append(
            tip(
                "keys",
                "No keys yet. A submission needs a key for every dataset (spec §4.9). I open bins without keys. You don't get to.",
                _SPEC,
            )
        )
    return out


def _codelist_tips(data: dict) -> list[Tip]:
    def tip(key, text, source, who=RACCOON):
        return _situation("codelists", key, who, text, source)

    if data.get("linked_to"):
        return [
            tip(
                "linked",
                "This list is linked, so it is read-only here. Use Change source… to alter it, or Unlink. Till Unlink do you part.",
                "UI.md 'Linked codelists'",
                BADGER,
            )
        ]
    if data.get("external"):
        return []
    terms = _dicts(data.get("terms"))
    if not terms:
        return [
            tip(
                "empty",
                "No terms yet. A codelist needs at least one, or an external dictionary instead. Right now it's as empty as a Monday inside.",
                "DEFINEXML.md §2",
            )
        ]
    decoded = sum(1 for t in terms if t.get("decode") is not None)
    if 0 < decoded < len(terms):
        return [
            tip(
                "decode",
                f"{decoded} of {len(terms)} terms have a Decode. It has to be all of them or none. No half measures. We've seen how that show ends.",
                "XMLYAML.md §9",
            )
        ]
    return []


def _method_tips(data: dict) -> list[Tip]:
    if not _blank(data.get("description")):
        return []
    return [
        _situation(
            "methods",
            "description",
            RACCOON,
            "No description yet, and a method must have one (spec §5.3.14). Dead programmers explain no code. Write it while you can.",
            _SPEC,
        )
    ]


def _comment_tips(data: dict) -> list[Tip]:
    if not _blank(data.get("description")) or _list(data.get("documents")):
        return []
    return [
        _situation(
            "comments",
            "empty",
            RACCOON,
            "No text and no document: a lint error (spec §5.3.15). A comment with nothing to say. It has a bright future in management.",
            _SPEC,
        )
    ]


def _whereclause_tips(data: dict) -> list[Tip]:
    conditions = _dicts(data.get("conditions"))
    if not conditions:
        return [
            _situation(
                "whereclauses",
                "empty",
                RACCOON,
                "No conditions yet. A where clause needs at least one (spec §5.3.9.2.1-§5.3.10.2). In space, no one can hear you filter.",
                _SPEC,
            )
        ]
    datasets = {
        c["variable"].split(".", 1)[0].upper()
        for c in conditions
        if isinstance(c.get("variable"), str) and "." in c["variable"]
    }
    if len(datasets) > 1 and not data.get("comment"):
        return [
            _situation(
                "whereclauses",
                "join",
                RACCOON,
                "Two or more datasets, no join comment. Unless one of them holds every variable, the build says: I'm sorry Dave, I'm afraid I can't do that.",
                _SPEC,
            )
        ]
    return []


def _valuelist_tips(data: dict) -> list[Tip]:
    entries = _dicts(data.get("entries"))
    if not entries:
        return [
            _situation(
                "valuelists",
                "empty",
                RACCOON,
                "No entries yet, and the schema wants at least one: a lint error. An empty bin in winter. This is how raccoon tragedies begin.",
                f"DEFINEXML.md §2; {_SPEC}",
            )
        ]
    bare = sum(1 for e in entries if not e.get("where"))
    if bare:
        return [
            _situation(
                "valuelists",
                "where",
                RACCOON,
                f"{_n(bare, 'entry has', 'entries have')} no where clause, so lint will object (spec §5.3.9.2.1). Dude, where's my clause?",
                _SPEC,
            )
        ]
    return []


def _analysis_tips(data: dict) -> list[Tip]:
    results = _dicts(data.get("results"))
    if not results:
        return [
            _situation(
                "analysis_results",
                "empty",
                RACCOON,
                "No results yet. A display file holds its analysis results, so add the first one. If you build it, they will come.",
                "XMLYAML.md §3",
            )
        ]
    for result in results:
        names = {
            str(d.get("dataset")).upper()
            for d in _dicts(result.get("datasets"))
            if d.get("dataset")
        }
        if len(names) > 1 and not result.get("join_comment"):
            return [
                _situation(
                    "analysis_results",
                    "join",
                    RACCOON,
                    "A result spans several datasets without the required join comment (ARM §5.3.6). What we've got here is failure to communicate.",
                    _SPEC,
                )
            ]
    return []


def _study_tips(data: dict) -> list[Tip]:
    study = data.get("study")
    if not isinstance(study, dict) or not _blank(study.get("description")):
        return []
    return [
        _situation(
            "study",
            "description",
            RACCOON,
            "The study has no description, which is required (spec §5.3.4.3). Kafka got a whole Trial out of never explaining it. You get a lint warning.",
            _SPEC,
        )
    ]


def _listing_tips(kind: str, field: str, what: str):
    def tips(data: dict) -> list[Tip]:
        if _list(data.get(field)):
            return []
        return [
            _situation(
                kind,
                "empty",
                RACCOON,
                f"No {what} listed yet. I checked twice. Not even a body to hide.",
                "XMLYAML.md §3",
            )
        ]

    return tips


_OBJECT_TIPS = {
    "study": _study_tips,
    "standards": _listing_tips("standards", "standards", "standards"),
    "documents": _listing_tips("documents", "documents", "documents"),
    "datasets": _dataset_tips,
    "codelists": _codelist_tips,
    "methods": _method_tips,
    "comments": _comment_tips,
    "whereclauses": _whereclause_tips,
    "valuelists": _valuelist_tips,
    "analysis_results": _analysis_tips,
}

_UNUSED_NOUNS = {
    "codelists": "codelist",
    "methods": "method",
    "comments": "comment",
    "whereclauses": "where clause",
    "valuelists": "value list",
}


def _overview_tips(context: dict) -> list[Tip]:
    def tip(key, text, source):
        return _situation("overview", key, RACCOON, text, source)

    out = []
    counts = context.get("counts")
    if isinstance(counts, dict) and not _count(counts.get("datasets")):
        out.append(
            tip(
                "empty",
                "No datasets yet. + next to Datasets starts one; Switch… can import an existing define.xml. It's quiet. Too quiet. Someone always dies next.",
                "UI.md 'Basics'",
            )
        )
    check = _dict(context.get("check"))
    errors, warnings = _count(check.get("errors")), _count(check.get("warnings"))
    if errors or warnings:
        out.append(
            tip(
                "last-check",
                f"Last check: {_n(errors, 'error')}, {_n(warnings, 'warning')}. Show results links each one to its object. Bring out your dead!",
                "UI.md 'Checking and output'",
            )
        )
    unused = _count(context.get("unused_total"))
    if unused:
        out.append(
            tip(
                "unused",
                f"{_n(unused, 'unused object')} lying around. The overview tiles show which kinds. I see dead objects.",
                "UI.md 'Basics'",
            )
        )
    return out


def _check_line(check: dict) -> Tip:
    errors, warnings = _count(check.get("errors")), _count(check.get("warnings"))

    def tip(key, who, text, source):
        return Tip(f"check-{key}", who, text, "check", source)

    if check.get("build_error"):
        return tip(
            "build",
            BADGER,
            "A build error stops define.xml being written, e.g. an unresolved reference or an OID clash. It's dead, Jim.",
            "CLI.md `define build`",
        )
    if errors:
        return tip(
            "errors",
            BADGER,
            "The file builds, but errors mean a broken schema, reference or must/shall rule (DEFINEXML.md §3). Frankly, my dear, I do give a damn.",
            "CLI.md `define lint`; DEFINEXML.md §3",
        )
    if check.get("xsd_available") is False:
        return tip(
            "no-xsd",
            RACCOON,
            "No errors found, but the schema check didn't run. Ignorance is bliss. To end it, point DEFINEYAML_SCHEMA_DIR at define-xml/schema.",
            "UI.md 'Checking and output'",
        )
    if warnings:
        return tip(
            "warnings",
            RACCOON,
            f"No errors. {_n(warnings, 'warning')}: 'should' rules, orphans and the like. 'Tis but a scratch. Still, rummage before submitting.",
            "CLI.md `define lint`",
        )
    return tip(
        "clean",
        RACCOON,
        "No errors or warnings from lint, build and schema. Enjoy it, nothing good lasts. It isn't a Pinnacle 21 check, for a start.",
        "DEFINEXML.md §4",
    )


# Tips are written for the web editor. What the desktop one calls or does differently:
# (in the text, on the desktop). Texts keep the limit and the facts either way.
DESKTOP_WORDS = (
    ("Check saves, then lists", "Check offers to save, then lists"),
    ("Ctrl/⌘+K or / filters the sidebar, Enter", "Ctrl+P finds anything, Enter"),
    (
        "Give a standard a file from your standards folder, and + can build datasets and codelists from it. Typing them by hand",
        "`define edit`, the web editor, can build datasets and codelists from a standards file. Typing them by hand",
    ),
    ("Rename a saved entry with its ✎ and", "Use Rename entry and"),
    (
        "⤢ opens one variable as a full form, and Alt+↑/↓ steps through the rest.",
        "Select a variable and its full form opens beside the table.",
    ),
    (
        "A value outside the codelist shows amber. Codes",
        "The codelist suggests values. Codes",
    ),
    (
        "or with + Add variable(s) from standards when one is attached.",
        "or take some from another dataset with Copy from.",
    ),
    (
        "Use Change source… to alter it, or Unlink.",
        "Unlink keeps the terms and drops the link.",
    ),
    (
        "+ next to Datasets starts one; Switch… can import",
        "New object starts one; the File menu can import",
    ),
    (
        "Show results links each one to its object.",
        "Double-click one to open its object.",
    ),
    ("The overview tiles show", "The cards show"),
    ("The Problems panel above the form has", "The check panel has"),
    ("delete is in the ⋯ menu", "delete is in the Edit menu"),
    ("Ctrl/⌘+S", "Ctrl+S"),
)


def desktop_tips_for(context: dict) -> list[Tip]:
    """tips_for, naming the desktop editor's controls."""
    return [replace(tip, text=_desktop(tip.text)) for tip in tips_for(context)]


def _desktop(text: str) -> str:
    for web, desktop in DESKTOP_WORDS:
        text = text.replace(web, desktop)
    return text


def tips_for(context: dict) -> list[Tip]:
    """The tips for what is on screen: ones about its current state first, then the
    general ones for its kind. An unknown kind has none; "check" has exactly one."""
    context = _dict(context)
    kind = context.get("kind")
    if kind == "check":
        return [_check_line(_dict(context.get("check")))]
    if not isinstance(kind, str) or kind not in GENERAL:
        return []

    def tip(key, text, source):
        return _situation(kind, key, RACCOON, text, source)

    out = []
    if context.get("new"):
        out.append(
            tip(
                "new",
                "Not saved yet: this object is not a file in the tree until you save it. One power cut and it never existed. Like tears in rain.",
                "UI.md 'Basics'",
            )
        )
    elif context.get("dirty"):
        out.append(
            tip(
                "dirty",
                "Unsaved changes. Ctrl/⌘+S saves them; leaving without saving asks first. Death won't ask. Neither will a power cut.",
                "UI.md 'Basics'",
            )
        )
    check = _dict(context.get("check"))
    if check.get("stale"):
        out.append(
            tip(
                "stale",
                "The last check is older than your latest save, and it never re-runs by itself. You're trusting a ghost. Re-check when ready.",
                "UI.md 'Checking and output'",
            )
        )
    findings = _dict(context.get("findings"))
    if _count(findings.get("errors")) or _count(findings.get("warnings")):
        out.append(
            tip(
                "findings",
                "The last check flagged this one. The Problems panel above the form has the autopsy report. I brought popcorn.",
                "UI.md 'Checking and output'",
            )
        )
    if kind == "overview":
        out += _overview_tips(context)
    else:
        out += _OBJECT_TIPS[kind](_dict(context.get("data")))
        if context.get("unused") and kind in _UNUSED_NOUNS:
            out.append(
                tip(
                    "unused",
                    f"Nothing references this {_UNUSED_NOUNS[kind]} yet. Put it to use, or out of its misery: delete is in the ⋯ menu.",
                    "UI.md 'Basics', 'Editing'",
                )
            )
    return out + list(GENERAL[kind])
