"""Tree operations of the desktop editor: create, import, new object, delete, rename.
No GUI.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path

from lxml import etree

from defineyaml import tree
from defineyaml.scaffold import scaffold_tree
from defineyaml.xml_import import ImportError_, import_define_xml
from defineyaml_editor import rename as renaming
from defineyaml_editor import usages
from defineyaml_editor.setup_tree import new_tree_dir, study_fields


def create_tree(
    parent: str, name: str, study_name: str, protocol_name: str = ""
) -> Path:
    """Raises ValueError or scaffold.ScaffoldError."""
    target = new_tree_dir(parent, name)
    if not study_name.strip():
        raise ValueError("a study name is required")
    fields = study_fields(
        {"study_name": study_name, "protocol_name": protocol_name or study_name}
    )
    scaffold_tree(target, **fields)
    return target


def import_tree(
    source: Path, parent: str, name: str, force_lang_en: bool = False
) -> tuple[Path, str]:
    """(new tree, the importer's report). Raises ValueError."""
    target = new_tree_dir(parent, name)
    out = io.StringIO()
    try:
        # the importer reports by printing
        with redirect_stdout(out):
            import_define_xml(source, target, force_lang_en=force_lang_en)
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"not well-formed XML: {exc}") from exc
    except (ImportError_, OSError) as exc:
        raise ValueError(str(exc)) from exc
    return target, out.getvalue()


NEW_KINDS = [k for k, spec in tree.KIND_SPECS.items() if not spec.singleton]


def skeleton(kind: str, name: str, *, external: bool = False) -> dict:
    """The starting data of a new object. Required fields the user has to fill are
    left out, so they show as errors until filled."""
    if kind == "datasets":
        return {"name": name, "variables": []}
    if kind == "codelists":
        if external:
            return {"name": name, "external": {}}
        return {"name": name, "terms": []}
    if kind == "methods":
        return {"name": name, "type": "Computation"}
    if kind == "comments":
        return {}
    if kind == "whereclauses":
        return {"conditions": []}
    if kind == "valuelists":
        return {"entries": []}
    if kind == "analysis_results":
        return {"name": name, "results": []}
    raise ValueError(f"can't create {kind}")


def used_by(root: Path, kind: str, key: str) -> list[str]:
    return [
        f"{u['kind']}/{u['key']} ({u['field']})"
        for u in usages.usages_for(root, kind, key)["used_by"]
    ]


def delete(root: Path, kind: str, key: str) -> None:
    tree.delete_object(root, kind, key)


def rename(root: Path, kind: str, key: str, new_key: str, new_name: str) -> dict:
    """Move the file and/or change name:, updating references. {key, updated}."""
    return renaming.rename_object(root, kind, key, new_key=new_key, new_name=new_name)


def rename_variable(root: Path, key: str, old: str, new: str) -> dict:
    return renaming.rename_variable(root, key, old, new)


def rename_value(root: Path, key: str, old: str, new: str) -> dict:
    return renaming.rename_value(root, key, old, new)


def rename_entry(root: Path, kind: str, old: str, new: str) -> dict:
    return renaming.rename_entry(root, kind, old, new)


def set_dataset_order(root: Path, names: list[str]) -> None:
    """study.yaml's dataset_order: (names, not file keys), as the web editor writes it.
    Raises tree.NotFoundError or a validation error."""
    study = tree.read_object(root, "study", "study")
    study["dataset_order"] = names
    tree.save_object(root, "study", "study", study)
