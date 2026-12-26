# defineyaml-editor - design log

What both editors share: rename, usages, preferences, findings, tips, scaffolding,
version-control preferences and the CT / standards sources (`cdisc/`).

- **Its own package** (2026-12-26): the desktop editor used these from `defineyaml-ui`, so
  installing it installed a web server. **Rejected**: fastapi / uvicorn as an extra of
  `defineyaml-ui` (`define edit` would break on a plain install); moving the modules into
  `defineyaml` (core is the format and the CLI, and would gain duckdb).
- **No fastapi, uvicorn or `defineyaml_ui` imports**, direct or through a dependency:
  `defineyaml-qt/tests/test_qt_app.py` checks both.

Why these modules work the way they do is in the [UI design log](../defineyaml-ui/CLAUDE.md),
which covers them together with the screens that use them: §1 "Helpers", "References and
renames", "Version control", and §2 (CT / standards).
