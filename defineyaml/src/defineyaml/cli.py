from __future__ import annotations

import sys
from pathlib import Path

import typer

from .fmt import format_tree
from .linker import LinkError
from .lint import run_lint
from .scaffold import ScaffoldError, scaffold_tree
from .xml_emit import write_define_xml
from .xml_import import ImportError_, import_define_xml

app = typer.Typer(
    name="define",
    help="define.xml v2.1 distributed editor",
    no_args_is_help=False,
)


@app.callback(invoke_without_command=True)
def _default(ctx: typer.Context) -> None:
    """Run with no subcommand: open the web editor to a launcher screen - reopen a
    recently used tree, browse to a folder, or create a new one. Use `define edit`
    for an explicit --source / --host / --port, or `define --help` for the full
    command list.
    """
    if ctx.invoked_subcommand is not None:
        return
    _serve_editor(None, "127.0.0.1", None, open_browser=True)


def _serve_editor(
    source: Path | None, host: str, port: int | None, *, open_browser: bool
) -> None:
    """Start the local editor server. `source` None starts it on the launcher screen -
    the frontend then opens a recent tree, browses to one, or creates one, and the
    server adopts it. A real tree (from `define edit`) is added to the recent list so
    the launcher offers it next time.
    """
    try:
        from defineyaml_editor import config as editor_config
        from defineyaml_ui.serve import PortUnavailableError, serve
    except ModuleNotFoundError as exc:
        typer.echo(
            "error: the editor needs the defineyaml-ui package - install with: uv sync --all-packages"
        )
        raise typer.Exit(code=1) from exc

    root = source.resolve() if source is not None and source.is_dir() else None
    if root is not None:
        editor_config.remember_tree(root)

    try:
        code = serve(root, host, port, open_browser=open_browser, echo=typer.echo)
    except PortUnavailableError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=1) from exc
    if code:
        raise typer.Exit(code=code)


@app.command()
def init(
    destination: Path = typer.Option(
        Path("define"), "--destination", help="Root of the file tree to create"
    ),
) -> None:
    """Scaffold a new define/ file tree (build order step 0, CLAUDE.md §2).

    Creates a subdirectory for every object kind, plus a minimal study.yaml. Prompts
    only for the fields Define-XML actually requires (an ODM file OID, the Study's own
    OID/name/protocol name, and the MetaDataVersion's OID/name) - everything else stays
    hand-editable in study.yaml afterward, same as any other file in the tree.
    """
    if destination.exists():
        typer.echo(f"error: {destination} already exists - refusing to overwrite")
        raise typer.Exit(code=1)

    file_oid = typer.prompt("ODM file OID")
    study_oid = typer.prompt("Study OID")
    study_name = typer.prompt("Study name")
    protocol_name = typer.prompt("Protocol name")
    metadata_version_oid = typer.prompt("MetaDataVersion OID")
    metadata_version_name = typer.prompt("MetaDataVersion name")

    try:
        scaffold_tree(
            destination,
            file_oid=file_oid,
            study_oid=study_oid,
            study_name=study_name,
            protocol_name=protocol_name,
            metadata_version_oid=metadata_version_oid,
            metadata_version_name=metadata_version_name,
        )
    except ScaffoldError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(f"created {destination}")


@app.command()
def build(
    source: Path = typer.Option(
        Path("define"), "--source", help="Root of the define/ file tree"
    ),
    output: Path = typer.Option(
        Path("define.xml"), "--output", help="Path to write the generated define.xml"
    ),
) -> None:
    """File tree -> define.xml (build order step 2). Runs the linker pass, then emits XML."""
    try:
        write_define_xml(source, output)
    except LinkError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(f"wrote {output}")


@app.command()
def fmt(
    source: Path = typer.Option(
        Path("define"), "--source", help="Root of the define/ file tree to reformat"
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Don't write anything; exit 1 if any file isn't canonically formatted",
    ),
) -> None:
    """Canonical formatting: model key order, 2-space indent, consistent quoting (build order step 5)."""
    if not source.is_dir():
        typer.echo(f"error: {source} is not a directory")
        raise typer.Exit(code=1)
    result = format_tree(source, check=check)
    for path, message in result.errors:
        typer.echo(f"error: {path}: {message} (left unformatted)")
    for path in result.changed:
        typer.echo(f"{'would reformat' if check else 'reformatted'} {path}")
    summary = "would be reformatted" if check else "reformatted"
    typer.echo(
        f"{len(result.changed)} file(s) {summary}, {len(result.unchanged)} unchanged"
        + (f", {len(result.errors)} with errors" if result.errors else "")
    )
    if result.errors or (check and result.changed):
        raise typer.Exit(code=1)


@app.command()
def lint(
    source: Path = typer.Option(
        Path("define"), "--source", help="Root of the define/ file tree to lint"
    ),
) -> None:
    """Xref integrity, orphans, and CLAUDE.md's documented conventions (build order step 4)."""
    findings = run_lint(source)
    for finding in findings:
        typer.echo(str(finding))
    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    infos = sum(1 for f in findings if f.severity == "info")
    typer.echo(f"{errors} error(s), {warnings} warning(s), {infos} info")
    if errors:
        raise typer.Exit(code=1)


@app.command()
def edit(
    source: Path = typer.Option(
        Path("define"), "--source", help="Root of the define/ file tree to edit"
    ),
    host: str = typer.Option(
        "127.0.0.1", "--host", help="Interface to bind the local editor server to"
    ),
    port: int | None = typer.Option(
        None,
        "--port",
        min=0,
        max=65535,
        help="Port to bind the local editor server to",
        show_default="8765, or a free port if it is taken",
    ),
    open_browser: bool = typer.Option(
        True, "--open/--no-open", help="Open the editor in a browser on startup"
    ),
) -> None:
    """Start the local web editor over the define/ file tree."""
    if not source.is_dir():
        typer.echo(
            f"note: {source} is not a directory - opening the launcher "
            "to pick a recent tree, browse to one, or create one"
        )
        source = None
    _serve_editor(source, host, port, open_browser=open_browser)


@app.command()
def gui(
    source: Path | None = typer.Option(
        None,
        "--source",
        help="Root of the define/ file tree to open",
        show_default="the start screen",
    ),
) -> None:
    """Open the native desktop editor (no browser, no server, no port)."""
    if source is not None and not source.is_dir():
        typer.echo(f"error: {source} is not a directory")
        raise typer.Exit(code=1)
    try:
        from defineyaml_qt.app import NoDisplayError, run
    except ImportError as exc:  # the package, PySide6 or a system library Qt needs
        hint = (
            "this binary doesn't include it: download define-gui from "
            "https://github.com/gxpware/defineyaml/releases"
            if getattr(sys, "frozen", False)
            else "install with: uv sync --all-packages"
        )
        typer.echo(
            f"error: the desktop editor needs the defineyaml-qt package ({exc}) - {hint}"
        )
        raise typer.Exit(code=1) from exc
    try:
        code = run(source)
    except NoDisplayError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=1) from exc
    if code:
        raise typer.Exit(code=code)


@app.command(name="import")
def import_(
    define_xml: Path = typer.Argument(
        ..., help="Existing define.xml v2.1 to explode into the file tree"
    ),
    destination: Path = typer.Option(
        Path("define"), "--destination", help="Root of the file tree to write"
    ),
    force_lang_en: bool = typer.Option(
        False,
        "--force-lang-en",
        help="Discard TranslatedText that would otherwise stop the import "
        "(no text in the tree's language, or a repeated one)",
    ),
) -> None:
    """Parse an existing define.xml and explode it into the file tree (build order step 1)."""
    try:
        import_define_xml(define_xml, destination, force_lang_en=force_lang_en)
    except ImportError_ as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(f"wrote {destination}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
