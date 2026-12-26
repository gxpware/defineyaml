# **DefineYAML**

### Your define.xml called. It wants out of the spreadsheet.

**The Define-XML 2.1 platform for people who have suffered enough.**
Metadata-as-code. Local-first. Git-native. AI-ready. Free forever.

![The DefineYAML web editor: study overview, the ADSL variable table, a derivation method
with its SAS and R code, an analysis result, the Check dialog, who changed what in the History
dialog, and the define.html
preview](defineyaml-ui/docs/editor.gif)

**[⬇ Get it now. It's free. What are you waiting for, a kick-off meeting?](https://github.com/gxpware/defineyaml/releases)**

No account · no licence key · no "talk to sales" · no sales

---

*In a world where submission metadata lives in a spreadsheet...*
*where four programmers share one file, and one of them is on holiday with it open...*
*one badger 🦡 read the specification. All of it.*
*And one raccoon 🦝 was already in the building.*

**This submission season: every variable has an origin story.**

---

## You have a define.xml problem

`define.xml` is a deeply nested, namespace-encrusted XML document that a submission team
maintains in a spreadsheet, pastes into a vendor tool, and then argues about in email. You
know the file. It's called `define_v7_FINAL_final_TD_comments(2).xlsx`. Somebody has it
open. Nobody knows who.

You are already paying for this. In money, in weekends, or in both.

**Stop.** DefineYAML replaces the spreadsheet with a tree of small YAML files, one per
codelist, method, comment and value list, and a `define build` that turns them back into a
faithful `define.xml`.

- **Edit** it in a proper editor, with every field of the standard where you'd expect it.
- **Check** it against 80+ rules before somebody with a badge does.
- **Know** who changed what, and when, without asking around.
- **Ship** it, go home, and see your family. Reintroduce yourself if necessary.

`define import` takes the define.xml you already have. Today. In the middle of a study. And
you can bail out later if you hate it: your exit is one `define build` away.

You won't use it. But the door is right there. Vendors, take notes: that's what a door looks
like.

## Why you want it, by job title

| You are | You get |
|---|---|
| **A statistical programmer** | Every variable in one table, derivations as real code blocks, paste and undo on the desktop, and no cell that turned your version number into a date |
| **A biostatistician** | Analysis Results Metadata as a first-class citizen, traced from the table to the variable |
| **The CT owner** | Every NCI controlled terminology release on tap, free, and codelists that notice when they drift |
| **A reviewer** | A define.html preview, a list of what's wrong, and a name next to every change |
| **A team lead** | Parallel work, real merges, and a status report that isn't "it's in Dave's inbox" |
| **IT security** | A tool that runs locally, with no cloud, no account and no telemetry. Breathe |
| **Procurement** | Nothing to do. €0. Take the afternoon off |

## What you get

**🔁 Round-trip fidelity.** Import, edit, build. CDISC's own SDTM and ADaM example files go
in and come out with nothing dropped, and a test proves it on every change. If the importer
meets something it can't hold, it says so. Out loud. In a report.

**🧬 100% of the Define-XML 2.1 vocabulary.** Every element and attribute in the spec's
tables, plus ARM 1.0: datasets, variables, value-level metadata, where clauses, methods,
comments, external dictionaries, multilingual text, analysis results. Another test proves
*that*, and both editors have a proper input for every field.

**🛡️ Shift-left compliance.** `define lint` runs 80+ named checks drawn from
Define-XML 2.1, ODM 1.3.2, SDTMIG 3.4 and ADaMIG 1.3, and names the rule, the object and
the spec section. XSD validation included. Find it now, or let the agency find it. Your call.

**🕵️ Total traceability, zero effort.** Is your study under Git or Subversion? Then
DefineYAML can commit every save for you, with a message that says what changed, where, and
who did it. More on this below, because we are insufferable about it.

**🖥️ Two editors, one source of truth.** Web or native desktop. Same files, same rules.

**📚 Standards, included.** Scaffold a whole dataset from your IG in one click. Pull its
codelists from CT. Link `--TESTCD` to `--TEST` so they can never disagree again.

**⚡ CI/CD-ready.** One command-line tool: `init`, `import`, `lint`, `fmt`, `build`. It has
exit codes and pre-commit hooks. Your define.xml can now fail a pipeline, like a grown-up.

**🤖 AI-ready, and we didn't even add AI.** It's small, plain, documented text files. Anything
that can read can read them: people, scripts, language models, the thing in the bin.

**🔒 Local-first, zero-trust.** Your metadata stays on your machine. The editor's link has a
new secret every run, so colleagues on the same server can't wander in. It contacts NCI for
terminology, your own repository if you tell it to, and nobody else. No telemetry. We don't
want to know.

## Git and Subversion, without learning Git or Subversion

*Requires a tree in a Git or Subversion working copy and the `git` or `svn` you already
have. No repository, no such command? Everything else works the same.*

Turn it on once. After that:

- **Auto-commit.** Save an object, and the change is committed with a message written for
  you: `Edit dataset adsl: label, variables AGE, SEX`. Never write "updates" again.
- **Who did what, when, to what.** Open any object and press **History**: every version,
  every author, every date, and the *actual fields* that changed, not a wall of `+` and `-`.
  Works on a dataset. Works on one lonely comment.
- **Time travel.** Restore an older version of an object. We looked into the DeLorean.
  This is cheaper.
- **Auto-pull and auto-push**, each with its own switch. Fast-forward only if you're
  careful, real merges if you live dangerously.
- **Conflicts for humans.** Mine or theirs, side by side, per file. Your YAML never fills
  up with `<<<<<<<`. It never force-pushes. It has manners.

`git blame` used to be a threat. Now it's a feature.

<sub>Every setting is off until you turn it on, and is yours alone, per study. Subversion has no
local commits, so an auto-commit there goes straight to the server. That's not us, that's
Subversion.</sub>

## Many hands, one define.xml, zero screaming

A define.xml is produced by people who would rather not be in the same room: the CT
owner, four statistical programmers, whoever "owns ADSL," a reviewer, and the person who
inherited the SDRG. In the usual workflow they take turns holding the file, and project
status is a description of whose inbox it's in.

With DefineYAML it's a normal repository:

- **Everyone works at once.** The MedDRA codelist and six new ADAE variables are
  different files. Git merges that without being asked. "Can you send me the latest
  define" stops being a sentence.
- **Every change has a name attached.** `git blame methods/adsl/trtsdt.yaml` is an audit
  log you got for free, not a 21 CFR Part 11 feature you licensed.
- **Diffs a human can read.** A derivation change is a two-line diff in a pull request,
  not line 31,204 of something you have to `xmllint --format` first. Derivation code is
  a `|` block scalar, not an Excel cell with smuggled newlines.
- **References by name**, not a hand-assigned OID counter that two people always bump
  to the same number in different branches. A typo'd reference fails the build instead
  of producing a define.html that links nowhere.
- **Comments explain why**, and never leak into the XML.
- **`define fmt`** gives one canonical layout, so the only conflicts left are real
  ones: two people on the *same* variable, who needed to talk anyway.

The 🦡 badgers regard this as the entire reason the project exists. The 🦝 raccoons
regard "distributed version control for regulatory metadata" as too many words and
have wandered back to the CT files, one of which is now missing.

## Pick your weapon

### The web editor: `define`

Opens in your browser, runs on your machine. Everything editable, a live CT and standards
browser, a where-clause builder that reads your condition back to you, and define.html
one click away, because apparently that's the bar now.

What you are looking at up there, annotated by the 🦝 raccoons, who are **furious**:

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

### The desktop editor: `define gui`

![The native desktop editor in its dark theme: the study overview with a card per kind of
object](defineyaml-qt/docs/desktop.png)

Native windows. No browser, no server, no port. It comes in 🔥 *Dumpster fire* (dark), 🌅
*Roadkill at dawn* (light) and 👔 *My manager is watching*, which is one keystroke away
(Ctrl+B) and looks exactly like software that nobody enjoys.

A badger and a raccoon give advice in both editors. It is accurate, it cites the spec, and
it has a poor attitude. You can turn them off. They'll remember.

*Its own download (`define-gui`, below), not part of the `define` binary.*

## DefineYAML vs. The Spreadsheet

| | The spreadsheet | DefineYAML |
|---|---|---|
| Two people editing | "Are you still in it?" | Yes. Both. Now |
| Who changed this, and when? | A yellow cell | Name, date, exact field |
| Broken reference | Found by the reviewer | Fails the build |
| Derivation code | One cell, 900 characters, no line breaks | Real code, real diffs |
| Undo yesterday | `_backup_old2.xlsx` | Restore |
| Leaving | A migration project | It's text files. And `define build` |
| Price | Your will to live | €0 |

## "Smart mode" and the CDISC Library API

DefineYAML briefly integrated with the **CDISC Library API**, and it was a genuinely
enriching experience, in the sense that CDISC's revenue was enriched and our experience
was not. The interesting half returns `403` without a paid membership, the free half is
reachable by knowing which undocumented endpoint works this quarter, and the whole thing
sells access to spreadsheets the U.S. government already publishes for free. A public
good, plus a login page, called "the platform."

So we retired it (the client is kept as a small museum exhibit). Instead:

- **NCI EVS**: the *exact same* CDISC CT, free, no key, one file per standard per
  quarter, back to 2011. Downloaded on demand, cached forever.
- **A local folder of CDISC CSV exports** you drop in by hand. DefineYAML reads them.
  It does not phone anyone.

Turns out you can have the metadata without the membership. Who knew. (CDISC knew.)

## Install it. Now. We'll wait

Self-contained binaries on the [Releases](https://github.com/gxpware/defineyaml/releases)
page, no Python needed:

| Platform | Asset |
|---|---|
| Debian / Ubuntu | `defineyaml_<v>_<arch>.deb` → `sudo apt install ./…` |
| Arch | `defineyaml-<v>-<arch>.pkg.tar.zst` → `sudo pacman -U ./…` |
| Windows | `DefineYAML-<v>-x64.msi` or `define-windows-x86_64.zip` |
| macOS | `define-macos-<arch>.tar.gz` (then `xattr -dr com.apple.quarantine ./define`) |
| Other Linux | `define-linux-<arch>.tar.gz` |

The desktop editor is a folder to unpack anywhere, no installer. Run `define-gui`
(`define-gui.exe`), with a tree as argument if you like:

| Platform | Asset |
|---|---|
| Linux | `define-gui-linux-<arch>.tar.gz` (x86_64: glibc 2.36+; aarch64: 2.39+) |
| Windows | `define-gui-windows-x86_64.zip` |
| macOS 14+ (arm64) | `define-gui-macos-arm64.tar.gz` (then `xattr -dr com.apple.quarantine DefineYAML.app`) |

Nothing is signed, so Windows and macOS will say so. Qt is inside under the LGPL: see
`THIRD_PARTY_NOTICES` in the download.

The downloads don't include CDISC's XSD files. For schema validation there, point
`DEFINEYAML_SCHEMA_DIR` at a copy of [`define-xml/schema/`](define-xml/schema/). Without it, Check says
plainly that schema validation didn't run. Lint works either way.

Then, on the submission you already have:

```sh
define import define.xml     # your file, now a tree of YAML
define                       # edit it in the browser
define lint                  # hear the truth
define build                 # a define.xml again
```

Four commands. If you're not convinced after those, delete the folder and go back to the
spreadsheet. It missed you.

From source: `uv sync --all-packages`, then
`uv run define --help` or `uv run define gui`. See [`SETUP.md`](SETUP.md).

## Objections, handled

- **"We already have a tool."** Good. Import its define.xml here and run `define lint` on it.
  Bring a chair.
- **"We're mid-study."** That's what `define import` is for. OIDs are kept.
- **"What if you disappear?"** Your data is text files on your disk, the licence is MIT and
  the source is right here. We are nocturnal, not essential.
- **"Is it validated?"** For your intended use, in your environment? Only you can do that. We
  bring a large automated test suite, and it's yours to run: `uv run pytest`.
- **"Does it replace Pinnacle 21?"** No. Run both. We just get to you first, and we're
  quieter about it.
- **"Why YAML?"** Because you can read it, diff it, merge it and comment it. Pick another
  format that does all four, then come back and apologise.
- **"It's free. What's the catch?"** You'll have to listen to the raccoons.

## What the critics say

> "I have read all of section 5.3. It moved me."
> 🦡 *Badger, lead reviewer*

> "Used to be, a raccoon could live for months in a hidden column. This has ruined us."
> 🦝 *Raccoon, displaced*

> "It found eleven errors before breakfast. There was no breakfast."
> 🦡 *Badger, quality*

> "Zero stars. Nothing left to rummage through."
> 🦝 *Raccoon, procurement*

<sub>All testimonials are from animals, who were paid in scraps. We'll add the humans when they
stop crying with relief.</sub>

## But wait, there's more! (There's no more to pay)

| | Starter | Professional | Enterprise Platinum Raccoon |
|---|---|---|---|
| Everything | ✅ | ✅ | ✅ |
| Users | Unlimited | Unlimited | Unlimited, some nocturnal |
| Studies | Unlimited | Unlimited | Unlimited |
| Your data stays yours | ✅ | ✅ | ✅ |
| Support | [Issues](https://github.com/gxpware/defineyaml/issues) | [Issues](https://github.com/gxpware/defineyaml/issues) | [Issues](https://github.com/gxpware/defineyaml/issues), but you may call it a "partnership" |
| Price per month | €0 | €0 | €0, presented on a slide |

Act now, and it will cost the same tomorrow. We just think you should act now.

## Inside the box

*Define, but in YAML: Yet Another Metadata Liability. A modern metadata authoring platform
for turning one perfectly good XML file into several hundred perfectly auditable problems.*


| Part | What | Read |
|---|---|---|
| [`define-xml/`](define-xml/) | The standard: vendored XSDs, CDISC examples, schema facts and rules | [`DEFINEXML.md`](define-xml/DEFINEXML.md) |
| [`defineyaml/`](defineyaml/) | Core: YAML format, OIDs, import / build / lint / fmt, the CLI | [`XMLYAML.md`](defineyaml/XMLYAML.md), [`CLI.md`](defineyaml/CLI.md), [design log](defineyaml/CLAUDE.md) |
| [`defineyaml-editor/`](defineyaml-editor/) | What both editors share, no UI or web server | [design log](defineyaml-editor/CLAUDE.md) |
| [`defineyaml-ui/`](defineyaml-ui/) | Web editor and CT / standards browser | [`UI.md`](defineyaml-ui/UI.md), [`LOCALCT.md`](defineyaml-ui/LOCALCT.md), [design log](defineyaml-ui/CLAUDE.md) |
| [`defineyaml-qt/`](defineyaml-qt/) | Native desktop editor | [README](defineyaml-qt/README.md), [design log](defineyaml-qt/CLAUDE.md) |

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

## Feed the raccoons

DefineYAML is free. Raccoons are not. If it saved you a weekend, a licence fee or a
marriage, consider returning a small part of the difference:

- **[Ko-fi](https://ko-fi.com/tomas28868)**: once, or monthly, in a moment of weakness.
<!-- GitHub Sponsors (https://github.com/sponsors/gxpware) and Liberapay go here once their
     pages exist (.github/FUNDING.yml too). -->

€5 buys a badger a coffee, and it reads another section of the specification. €50 buys the
raccoons a bin of their own, and they stop using yours.

<sub>Donations are voluntary and change nothing: same software, same licence, no support contract,
no priority, no influence on what a check reports. No goods or services are given in return,
and don't count on a tax deduction.</sub>

## Licence

MIT, see [`LICENSE`](LICENSE). Use it, sell it, fork it, put it in a product and charge your
sponsor for it. The badgers 🦡 are not liable and the raccoons 🦝 cannot be served.

---

<sub>**The small print, which is real even though the animals are not.** DefineYAML is provided
"as is", without warranty of any kind, express or implied, and to the extent the law allows
the authors and contributors are not liable for any claim, damage or other liability arising
from it or its use, including rejected submissions, missed deadlines, lost data and lost
weekends; the [`LICENSE`](LICENSE) is the text that counts. It is not validated software, not
a 21 CFR Part 11 or Annex 11 compliant system, and version history is not by itself a
regulatory audit trail. A clean check means that no rule we implement was broken; it is not
a promise that an agency or any validator will accept the file. You remain responsible for
validating the tool for your use, for what you submit, and for your backups. Nothing here is
regulatory, legal or career advice. This is an independent project, not affiliated with,
endorsed by or sponsored by CDISC, the FDA, the EMA, the NCI, Certara / Pinnacle 21, Microsoft,
or the owners of any film quoted by a badger. Names and trademarks belong to their owners.
What isn't checked is listed in [`DEFINEXML.md`](define-xml/DEFINEXML.md) §4. No raccoons
were harmed. Several spreadsheets were.</sub>
