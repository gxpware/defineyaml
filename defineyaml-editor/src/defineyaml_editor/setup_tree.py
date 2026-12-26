"""Creating and naming trees - the launcher logic the web and desktop editors share."""

from __future__ import annotations

from pathlib import Path

from defineyaml import oid as oidmod
from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS


def tree_label(root: Path) -> dict:
    """A friendly name for a recent tree - study name / protocol from its study.yaml
    if that reads, else just the folder name. Best-effort: a missing or malformed
    study.yaml just yields {"name": <folder>, "protocol": None}.
    """
    name, protocol = root.name, None
    try:
        study = (tree.read_object(root, "study", "study") or {}).get("study") or {}
        name = str(study.get("name") or "") or root.name
        protocol = str(study["protocol_name"]) if study.get("protocol_name") else None
    except (*LOAD_ERRORS, tree.NotFoundError, AttributeError):
        pass  # best-effort label; fall back to the directory name
    return {"name": name, "protocol": protocol}


def new_tree_dir(parent: str | None, name: str | None) -> Path:
    """parent/name for a tree the launcher is about to write (create or import):
    parent must exist, name must be one plain folder name. An existing non-empty
    folder is refused - import would otherwise clear it.
    """
    base = Path(parent or "").expanduser()
    name = (name or "").strip()
    if not base.is_dir():
        raise ValueError(f"{base} is not a directory")
    # "\\" separates on Windows, where "C:x" is a path too
    if name in ("", ".", "..") or "\\" in name or Path(name).name != name:
        raise ValueError("give a folder name")
    target = base / name
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"{target} already exists")
    return target


def study_fields(body: dict) -> dict:
    """The six fields scaffold_tree needs, from whatever the setup form sent - the
    frontend only asks for a study name and protocol name; the OIDs default off a slug
    of the study name (all overridable if the form sends them explicitly).
    """
    study_name = (body.get("study_name") or "").strip()
    protocol_name = (body.get("protocol_name") or study_name).strip()
    try:
        slug = oidmod.slugify(study_name)
    except ValueError:
        slug = "STUDY"
    return {
        "study_name": study_name,
        "protocol_name": protocol_name,
        "file_oid": (body.get("file_oid") or f"ODM.{slug}").strip(),
        "study_oid": (body.get("study_oid") or f"SDY.{slug}").strip(),
        "metadata_version_oid": (
            body.get("metadata_version_oid") or f"MDV.{slug}"
        ).strip(),
        "metadata_version_name": (
            body.get("metadata_version_name") or study_name or "MDV"
        ).strip(),
    }
