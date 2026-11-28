"""tree.move_object: a byte-for-byte file move inside one kind's directory."""

from __future__ import annotations

import pytest

from defineyaml import tree


def _method(root, key, text="name: M\ndescription: d  # kept\n"):
    path = tree.object_path(root, "methods", key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_move_keeps_bytes_and_prunes_empty_dirs(tmp_path):
    src = _method(tmp_path, "adsl/trtsdt")
    dst = tree.move_object(tmp_path, "methods", "adsl/trtsdt", "shared/start")
    assert dst == tmp_path / "methods" / "shared" / "start.yaml"
    assert dst.read_text() == "name: M\ndescription: d  # kept\n"
    assert not src.exists() and not src.parent.exists()  # empty methods/adsl/ removed
    assert (tmp_path / "methods").is_dir()  # the kind's own directory stays


def test_move_refuses_existing_target_escape_and_singletons(tmp_path):
    _method(tmp_path, "a")
    _method(tmp_path, "b")
    with pytest.raises(FileExistsError):
        tree.move_object(tmp_path, "methods", "a", "b")
    with pytest.raises(ValueError, match="invalid"):
        tree.move_object(tmp_path, "methods", "a", "../comments/a")
    with pytest.raises(tree.NotFoundError):
        tree.move_object(tmp_path, "methods", "nope", "c")
    with pytest.raises(ValueError, match="singleton"):
        tree.move_object(tmp_path, "study", "study", "x")
