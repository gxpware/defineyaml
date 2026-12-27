"""Help and About, for both editors. Texts only; each front end draws them its own way and
adds its own keyboard shortcuts.

`fact` must be true and useful without `joke` beside it. `plain=True` leaves out every
joke, face, and the parts that are nothing else (staff, joke deck): that is what the
desktop's "My manager is watching" theme and a web editor with helpers off show. Voice
and what is never joked about: defineyaml-ui/CLAUDE.md §1 "Helpers".
"""

from __future__ import annotations

from typing import Any

from defineyaml.scaffold import tool_version

from .helpers import BADGER, RACCOON

REPO = "https://github.com/gxpware/defineyaml"
FACES = {BADGER: "🦡", RACCOON: "🦝"}

# Names of controls that differ between the editors.
_WORDS = {
    "web": {
        "check": "Check define.xml",
        "open_finding": "Click a finding",
        "preview": "define.html ↗",
        "export": "define.xml ↗ opens the finished file, to save from the browser",
        "new": "Create",
        "stale": "Reload takes the other version and drops your edits. Keep mine lets "
        "your next Save replace it",
    },
    "desktop": {
        "check": "Check (F5)",
        "open_finding": "Double-click a finding",
        "preview": "Preview define.html",
        "export": "Export define.xml writes the finished file",
        "new": "New tree",
        "stale": "Reload takes the other version and drops your edits. Overwrite "
        "replaces it with yours",
    },
}

# (id, face, title, joke, ((title, fact, joke), ...))
_SECTIONS = (
    (
        "start",
        "🐣",
        "Getting started",
        "Six steps. Fewer than your SOP for naming a folder.",
        (
            (
                "Import a define.xml",
                (
                    "Import define.xml on the start screen turns the file into a new folder "
                    "of YAML files and reports anything it could not hold. The original is "
                    "not touched."
                ),
                (
                    "Like adopting a raccoon: it comes with a past, and it has already "
                    "eaten something."
                ),
            ),
            (
                "Or start from nothing",
                "{new} makes a folder with a starter study for you to fill in.",
                (
                    "No errors, no warnings, no regrets. This is the high point of the "
                    "project. Take a photo."
                ),
            ),
            (
                "Edit and save",
                (
                    "Every object is one small YAML file. Save writes that file and "
                    "keeps your comments, the key order and the fields you didn't touch."
                ),
                (
                    "There are two hard problems in programming: naming things, cache "
                    "invalidation, and off-by-one errors."
                ),
            ),
            (
                "Refer to things by name",
                (
                    "Variables, codelists, methods and comments point at each other by "
                    "name. The build makes the OIDs."
                ),
                "MT.ADSL.TRTSDT.2.FINAL was never a name. It was a ransom note.",
            ),
            (
                "Check it",
                (
                    "{check} builds the file, validates it against the schema if the XSD "
                    "files are there, and runs the lint rules."
                ),
                "Like a bathroom mirror at 6 a.m.: accurate, and not your friend.",
            ),
            (
                "Look at it, then let it go",
                (
                    "{preview} renders it with the stylesheet chosen in Preferences. "
                    "{export}."
                ),
                (
                    "Software is never finished. It is only released, like a raccoon from "
                    "a cat carrier."
                ),
            ),
        ),
    ),
    (
        "trouble",
        "🔥",
        "When it goes wrong",
        "Not if. We've met computers.",
        (
            (
                "Check found errors",
                (
                    "{open_finding} to go to its object. Start with build errors, such as a "
                    "broken reference: the schema can only be checked once the file builds."
                ),
                (
                    "99 little bugs in the code. Take one down, patch it around, 127 little "
                    "bugs in the code."
                ),
            ),
            (
                "Schema validation didn't run",
                (
                    "The downloads don't contain CDISC's XSD files. Set "
                    "DEFINEYAML_SCHEMA_DIR to a folder that has them. Lint works without."
                ),
                (
                    "Schrödinger's define.xml: valid and invalid until somebody opens the "
                    "box. The somebody is a reviewer."
                ),
            ),
            (
                "It won't save",
                (
                    "An object with validation errors is not written; the message names the "
                    "field. The file on disk stays as it was."
                ),
                "Computer says no. For once, computer also says why.",
            ),
            (
                "The file changed under you",
                "Someone else, or a pull, wrote the object after you opened it. {stale}.",
                "There can be only one. Per file. At a time.",
            ),
            (
                "define.xml shows up as raw code",
                (
                    "Some browsers no longer run XSLT (Chromium 159 doesn't), so they show "
                    "the source. define.html is ordinary HTML and opens anywhere."
                ),
                "The web giveth, and the web deprecateth.",
            ),
            (
                "An object is marked unused",
                (
                    "Nothing refers to it by name. Reference it, or delete it. Datasets and "
                    "analysis results need no reference and are never marked."
                ),
                "The raccoon prefers the term 'inventory'.",
            ),
            (
                "You deleted the wrong thing",
                (
                    "If the tree is in git or Subversion and the object was committed, "
                    "History of the tree restores it. Otherwise you need your own backup."
                ),
                (
                    "There are two kinds of people: those who make backups, and those who "
                    "are about to."
                ),
            ),
            (
                "None of the above",
                "Report it at " + REPO + "/issues, without any study data.",
                (
                    "Try turning it off and on again first. It won't help, but we respect "
                    "the old ways."
                ),
            ),
        ),
    ),
    (
        "glossary",
        "📖",
        "Glossary",
        "Every word here once ended a meeting.",
        (
            (
                "define.xml",
                (
                    "The file that describes a submission's datasets, variables, codelists "
                    "and derivations to its reviewer."
                ),
                "Metadata is data about data. This is anxiety about data.",
            ),
            (
                "OID",
                "The identifier one element of define.xml uses to point at another.",
                "Officially 'object identifier'. In practice, 'Oh. It's Duplicated.'",
            ),
            (
                "Codelist",
                "The values a variable may take, usually with what each one means.",
                "An enum with a steering committee.",
            ),
            (
                "Controlled Terminology (CT)",
                "The CDISC codelists, published by NCI in dated releases.",
                "Hundreds of experts agreed on these words. Imagine the catering.",
            ),
            (
                "Value-level metadata",
                (
                    "Separate definitions for different rows of one variable, for example "
                    "one per lab test in LBORRES."
                ),
                (
                    "Six columns in a trench coat, pretending to be one column. The raccoons "
                    "invented this."
                ),
            ),
            (
                "Where clause",
                (
                    "The condition that says which rows a definition or an analysis applies "
                    "to."
                ),
                "A query walks into a bar, sees two tables and asks: may I join you?",
            ),
            (
                "Origin",
                (
                    "Where a variable's values come from, such as Collected, Derived, "
                    "Assigned or Predecessor."
                ),
                (
                    "Every variable has an origin story. Nobody's parents get shot, but "
                    "there is usually a spreadsheet."
                ),
            ),
            (
                "Method",
                "How a derived value is computed: words, and optionally code.",
                "'It was hard to write, so it should be hard to read' is not one.",
            ),
            (
                "Analysis Results Metadata (ARM)",
                (
                    "Links a result in a table to the datasets, variables and code behind "
                    "it."
                ),
                "Costs one, and occasionally a leg.",
            ),
            (
                "XSD",
                (
                    "The schema: which elements and attributes may appear where. Passing it "
                    "says the shape is right, not the content."
                ),
                (
                    "It checks that you filled in the form. It does not check that you "
                    "are a horse."
                ),
            ),
            (
                "Lint",
                (
                    "Checks for rules the schema can't express, such as a reference that "
                    "leads nowhere."
                ),
                "Named after the stuff in your pocket. Just as hard to get rid of.",
            ),
            (
                "YAML",
                (
                    "The text format of the files here. Indentation has meaning, and tabs "
                    "are not allowed in it."
                ),
                "Short for 'YAML Ain't Markup Language': a name that is mostly denial.",
            ),
        ),
    ),
)

_ABOUT = (
    (
        "Licence",
        "MIT. Use it, change it, sell it, keep the notice.",
        "The badgers read all of it. It took them four minutes and they wept.",
    ),
    (
        "Source",
        REPO,
        "Open source: free as in speech, free as in beer, free as in raccoon.",
    ),
    (
        "Your data",
        (
            "Stays on this machine. The editor contacts NCI when you ask for terminology and "
            "your own repository if you use version control. No telemetry."
        ),
        "We don't know what you're doing, and we'd like to keep it that way.",
    ),
    (
        "Not validated",
        (
            "Validating it for your intended use is up to you. A clean check means no rule "
            "we implement was broken, not that an agency will accept the file."
        ),
        "It works on our machine. We are not shipping you our machine.",
    ),
    (
        "Not affiliated",
        (
            "An independent project, not endorsed by CDISC, the FDA, the EMA, the NCI or "
            "Certara / Pinnacle 21. Provided as is, without warranty."
        ),
        "We asked nobody for an endorsement, and nobody gave us one.",
    ),
)
_CREDITS = {
    "web": "Fonts: Inter and JetBrains Mono (SIL Open Font License). Classic "
    "define.html stylesheet: Lex Jansen (MIT).",
    "desktop": "Qt and PySide6 (LGPL). Classic define.html stylesheet: Lex Jansen (MIT).",
}
_CREDITS_JOKE = "Standing on the shoulders of giants. One of them is ticklish."

TAGLINES = (
    "Regulatory metadata, handled by nocturnal animals.",
    "Made by badgers. Tested by raccoons. Regretted by no one who can prove it.",
    "Turning one perfectly good XML file into hundreds of perfectly auditable problems.",
    "The best define.xml editor with a rabies policy.",
)

# (who, name, role, note)
STAFF = (
    (
        BADGER,
        "Brunhilde",
        "Chief Compliance Badger",
        "Read the whole specification in one night. Has not blinked since.",
    ),
    (
        RACCOON,
        "Bandit",
        "Head of Acquisitions",
        "Found your missing codelist. Also found your lunch.",
    ),
    (
        BADGER,
        "Mortimer",
        "Schema Archaeologist",
        "Digs through old namespaces. Some of them were still breathing.",
    ),
    (
        RACCOON,
        "Trash Gordon",
        "Quality Assurance",
        "Knocks things off the counter and files the noise as a defect.",
    ),
    (
        RACCOON,
        "The Night Shift",
        "DevOps",
        "Nobody hired them. The pipeline is green. We don't ask.",
    ),
    (
        BADGER,
        "Gerald",
        "Human Resources",
        "Has bitten four people. Three of the bites were in policy.",
    ),
)

JOKES = (
    (
        RACCOON,
        "There are 10 kinds of people: those who read binary, and those who have weekends.",
    ),
    (
        BADGER,
        "Why do programmers mix up Halloween and Christmas? Because OCT 31 = DEC 25.",
    ),
    (RACCOON, "I'd tell you a UDP joke, but you might not get it."),
    (BADGER, "I'd tell you a TCP joke, but I'd have to repeat it until you got it."),
    (
        BADGER,
        (
            "A tester walks into a bar. Orders a beer. Orders 0 beers. Orders -1 beers. Orders "
            "a lizard. The first real customer asks where the toilet is, and the bar burns down."
        ),
    ),
    (
        RACCOON,
        "Knock knock. Race condition. Who's there?",
    ),
    (
        BADGER,
        (
            "Get milk, and if they have eggs, get a dozen. The programmer came home with "
            "twelve cartons of milk. They had eggs."
        ),
    ),
    (
        RACCOON,
        (
            "How many programmers does it take to change a light bulb? None. That's a "
            "hardware problem."
        ),
    ),
    (
        BADGER,
        (
            "I had a problem, so I used a regular expression. Now I have two problems. And "
            "one of them matches the other."
        ),
    ),
    (RACCOON, "I had a problem, so I used threads. problems. two Now have I"),
    (
        BADGER,
        "An SQL query walks into a bar. It leaves at once: no table reservations.",
    ),
    (RACCOON, "There's no place like 127.0.0.1. Mostly because rent is due elsewhere."),
    (
        BADGER,
        "To understand recursion, press 'Another one' until you understand recursion.",
    ),
    (
        RACCOON,
        "It's not a bug. It's a stray feature. We feed it, and now it lives here.",
    ),
    (
        BADGER,
        "The code is self-documenting. So was the Titanic.",
    ),
    (
        RACCOON,
        "'Temporary fix', 2009 to present. Survived by three rewrites and one marriage.",
    ),
    (
        BADGER,
        "The cloud is just someone else's computer. The bin is just someone else's lunch.",
    ),
    (
        RACCOON,
        "My password is the last eight digits of pi.",
    ),
    (
        BADGER,
        "We do agile here. It means the deadline moves, and so do the exits.",
    ),
    (
        RACCOON,
        "I told HR I work well under pressure. They shut the lid.",
    ),
    (
        BADGER,
        "A statistician drowned crossing a river that was one metre deep on average.",
    ),
    (
        RACCOON,
        (
            "Three statisticians go hunting. One misses a metre left, one misses a metre "
            "right, and the third shouts: 'We got it!' The deer was fine. The deer has tenure."
        ),
    ),
    (
        BADGER,
        "A p-value walks into a bar at 0.051. The bartender says: 'You were so close.'",
    ),
    (
        RACCOON,
        "SAS programmers don't die. They just run out of semicolons",
    ),
    (
        BADGER,
        (
            "ERROR 180-322: Statement is not valid or it is used out of proper order. Also "
            "my wedding speech."
        ),
    ),
    (
        RACCOON,
        "Excel turned my date of birth into 38412. I have never felt so seen.",
    ),
    (
        BADGER,
        "Reviewing 10 lines of code: 10 comments. Reviewing 500 lines: 'Looks good to me.'",
    ),
    (
        RACCOON,
        "I'm not lazy. I'm in energy-saving mode, behind your fridge.",
    ),
    (
        BADGER,
        "My grandfather had the heart of a lion, and a lifetime ban from the zoo.",
    ),
    (
        RACCOON,
        "I was going to live forever. So far, so good.",
    ),
    (
        BADGER,
        (
            "Light travels faster than sound. That is why some people look clever until the "
            "status meeting."
        ),
    ),
    (
        RACCOON,
        "Where there's a will, there's a family meeting.",
    ),
    (
        BADGER,
        (
            "The graveyard is full of indispensable people. Their handover notes were "
            "'see email'."
        ),
    ),
    (
        RACCOON,
        (
            "The early bird gets the worm. The second mouse gets the cheese. The raccoon "
            "gets both, and the trap."
        ),
    ),
    (
        BADGER,
        "Meetings: where minutes are kept and hours are lost.",
    ),
    (
        RACCOON,
        "I asked for a raise. They said the budget was in a hidden column.",
    ),
)

RAIN_BUTTON = "Release the raccoons"
RAIN_OFF = (
    "Animations are off, so the raccoons are leaving on foot. Quietly. With your bin."
)


def manual(front: str, *, plain: bool = False) -> dict[str, Any]:
    """Everything Help and About show in `front` ("web" or "desktop")."""
    words = _WORDS[front]

    def rows(entries) -> list[dict[str, str]]:
        return [
            {
                "title": title,
                "fact": fact.format(**words),
                "joke": "" if plain else joke,
            }
            for title, fact, joke in entries
        ]

    return {
        "sections": [
            {
                "id": name,
                "face": "" if plain else face,
                "title": title,
                "joke": "" if plain else joke,
                "entries": rows(entries),
            }
            for name, face, title, joke, entries in _SECTIONS
        ],
        "about": {
            "version": tool_version(),
            "repo": REPO,
            "taglines": [] if plain else list(TAGLINES),
            "facts": rows(
                (*_ABOUT, ("Third-party work", _CREDITS[front], _CREDITS_JOKE))
            ),
            "staff": []
            if plain
            else [
                {"face": FACES[who], "name": name, "role": role, "note": note}
                for who, name, role, note in STAFF
            ],
            "jokes": []
            if plain
            else [{"face": FACES[who], "text": text} for who, text in JOKES],
            "rain_button": "" if plain else RAIN_BUTTON,
            "rain_off": "" if plain else RAIN_OFF,
        },
    }
