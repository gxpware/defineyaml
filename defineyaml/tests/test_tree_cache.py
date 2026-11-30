"""tree.py's mtime-keyed read cache: reads must still see every write, and a caller
mutating what read_object() returned must not change what the next read sees."""

from __future__ import annotations

import os
from pathlib import Path

from defineyaml import tree


def _write_codelist(root: Path, label: str) -> Path:
    path = root / "codelists" / "ny.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'name: "NY"\nlabel: {label}\ntype: text\nterms:\n- code: "Y"\n  decode: "Yes"\n',
        encoding="utf-8",
    )
    return path


def test_read_sees_external_edit(tmp_path: Path):
    path = _write_codelist(tmp_path, "First")
    assert tree.read_object(tmp_path, "codelists", "ny")["label"] == "First"
    _write_codelist(tmp_path, "Second label")
    # Same-size rewrites within one mtime tick are the edge case: force a distinct mtime.
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert tree.read_object(tmp_path, "codelists", "ny")["label"] == "Second label"
    assert tree.list_items(tmp_path, "codelists")[0]["label"] == "NY - Second label"


def test_read_sees_save_object(tmp_path: Path):
    _write_codelist(tmp_path, "First")
    data = tree.read_object(tmp_path, "codelists", "ny")
    data["label"] = "Saved through the editor"
    tree.save_object(tmp_path, "codelists", "ny", data)
    assert (
        tree.read_object(tmp_path, "codelists", "ny")["label"]
        == "Saved through the editor"
    )


def test_returned_data_is_a_private_copy(tmp_path: Path):
    _write_codelist(tmp_path, "First")
    data = tree.read_object(tmp_path, "codelists", "ny")
    data["label"] = "mutated in memory"
    data["terms"].append({"code": "N"})
    again = tree.read_object(tmp_path, "codelists", "ny")
    assert again["label"] == "First"
    assert len(again["terms"]) == 1
