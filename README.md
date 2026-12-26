# **DefineYAML**
### define.xml v2.1 editor - Define, But in YAML (Yet Another Metadata Liability)

*A modern metadata authoring platform for turning one perfectly good XML file into
several hundred perfectly auditable problems.*

---

## What it is

`define.xml` is a deeply nested, namespace-encrusted XML document that a submission team
maintains in a spreadsheet, pastes into a vendor tool, and then argues about in email.
DefineYAML replaces the spreadsheet with a tree of small YAML files - one per codelist,
method, comment, value list - and a `define build` that turns them back into a
byte-faithful `define.xml`. `define import` goes the other way, so you can adopt it on a
submission that already exists and bail out later if you hate it.

There's also a local web editor (`define`, or `define edit`) and a define.html preview,
because apparently that's the bar now.

![The DefineYAML web editor: study overview, the ADSL variable table, a derivation method
with its SAS and R code, an analysis result, the Check dialog, and the define.html
preview](defineyaml-ui/docs/editor.gif)

What you are looking at, annotated by the 🦝 raccoons, who are **furious**:

- **Overview.** Counts everything and flags what nobody uses. 🦝 *"Those codelists are not
  unused. We were SAVING them."*
- **ADSL.** Every variable in one table. 🦝 *"There were 240 hidden columns in the
  spreadsheet and we LIVED in there."*
- **Methods.** The derivation next to the code that does it. 🦝 *"Now they can see it says
  `if trtsdt = .` and that it was us."*
- **Analysis results.** Traced from the table back to the variable. 🦝 *"TRACED. Like
  common criminals."*
- **Check.** Names the rule, the object and the spec section, then takes you there. 🦝
  *"Rule this, section that. We were told there would be bins."*
- **define.html.** What the reviewer gets, before the reviewer gets it. 🦝 *Refuses to
  comment. Is biting the stylesheet.*

The 🦡 badgers have read the same six screens and would like to discuss section 5.3.11.

## Many hands, one define.xml, zero screaming

A define.xml is produced by people who would rather not be in the same room: the CT
owner, four statistical programmers, whoever "owns ADSL," a reviewer, and the person who
inherited the SDRG. In the usual workflow they take turns holding the file, and project
status is a description of whose inbox it's in.

With DefineYAML it's a normal git repo:

- **Everyone works at once.** The MedDRA codelist and six new ADAE variables are
  different files. Git merges that without being asked. "Can you send me the latest
  define" stops being a sentence.
- **Every change has a name attached.** `git blame methods/adsl/trtsdt.yaml` - an audit
  log you got for free, not a 21 CFR Part 11 feature you licensed.
- **Diffs a human can read.** A derivation change is a two-line diff in a pull request,
  not line 31,204 of something you have to `xmllint --format` first. Derivation code is
  a `|` block scalar, not an Excel cell with smuggled newlines.
- **References by name**, not a hand-assigned OID counter that two people always bump
  to the same number in different branches. A typo'd reference fails the build instead
  of producing a define.html that links nowhere.
- **Comments explain why**, and never leak into the XML.
- **`define fmt`** gives one canonical layout, so the only conflicts left are real
  ones - two people on the *same* variable, who needed to talk anyway.

The 🦡 badgers regard this as the entire reason the project exists. The 🦝 raccoons
regard "distributed version control for regulatory metadata" as too many words and
have wandered back to the CT files, one of which is now missing.

| Part | What | Read |
|---|---|---|
| [`define-xml/`](define-xml/) | The standard: vendored XSDs, CDISC examples, schema facts and rules | [`DEFINEXML.md`](define-xml/DEFINEXML.md) |
| [`defineyaml/`](defineyaml/) | Core: YAML format, OIDs, import / build / lint / fmt, the CLI | [`XMLYAML.md`](defineyaml/XMLYAML.md), [`CLI.md`](defineyaml/CLI.md), [design log](defineyaml/CLAUDE.md) |
| [`defineyaml-ui/`](defineyaml-ui/) | Web editor and CT / standards browser | [`UI.md`](defineyaml-ui/UI.md), [`LOCALCT.md`](defineyaml-ui/LOCALCT.md), [design log](defineyaml-ui/CLAUDE.md) |

## "Smart mode" and the CDISC Library API

DefineYAML briefly integrated with the **CDISC Library API**, and it was a genuinely
enriching experience, in the sense that CDISC's revenue was enriched and our experience
was not. The interesting half returns `403` without a paid membership, the free half is
reachable by knowing which undocumented endpoint works this quarter, and the whole thing
sells access to spreadsheets the U.S. government already publishes for free. A public
good, plus a login page, called "the platform."

So we retired it (the client is kept as a small museum exhibit). Instead:

- **NCI EVS** - the *exact same* CDISC CT, free, no key, one file per standard per
  quarter, back to 2011. Downloaded on demand, cached forever.
- **A local folder of CDISC CSV exports** you drop in by hand. DefineYAML reads them.
  It does not phone anyone.

Turns out you can have the metadata without the membership. Who knew. (CDISC knew.)

## Install

Self-contained binaries on the [Releases](https://github.com/gxpware/defineyaml/releases)
page - no Python needed:

| Platform | Asset |
|---|---|
| Debian / Ubuntu | `defineyaml_<v>_<arch>.deb` → `sudo apt install ./…` |
| Arch | `defineyaml-<v>-<arch>.pkg.tar.zst` → `sudo pacman -U ./…` |
| Windows | `DefineYAML-<v>-x64.msi` or `define-windows-x86_64.zip` |
| macOS | `define-macos-<arch>.tar.gz` (then `xattr -dr com.apple.quarantine ./define`) |
| Other Linux | `define-linux-<arch>.tar.gz` |

From source: `uv sync --all-packages`, then `uv run define --help`. See
[`SETUP.md`](SETUP.md).

## Contributing

PRs welcome. Bug reports welcome. Strong opinions about YAML anchor syntax also welcome,
though less likely to be actioned.

Maintained by a small nocturnal committee of **badgers 🦡 and raccoons 🦝**:

- 🦡 **badgers** dig: schema archaeology, XSD edge cases, the round-trip suite, the
  load-bearing sentence in the design log you weren't supposed to read. No badger has
  ever been talked out of a business rule it found in an errata document.
- 🦝 **raccoons** handle acquisitions (CT files left unattended on a shared drive) and
  QA, which they perform by knocking things off the counter and filing the stack trace
  as a feature request.

Badgers write the tests; raccoons find what the tests missed, usually at 2 a.m., usually
by touching it. A PR merged without review was a raccoon. A PR merged after a
400-comment thread on whether `OrderNumber` should be positional was a badger, and it
was right. Be kind to both; they work for scraps.

## Licence

MIT - see [`LICENSE`](LICENSE). The badgers 🦡 are not liable and the raccoons 🦝 cannot
be served.
