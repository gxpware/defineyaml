"""Where the launcher may write a new tree."""

import pytest

from defineyaml_editor.setup_tree import new_tree_dir


def test_a_plain_name_below_an_existing_folder(tmp_path):
    assert new_tree_dir(str(tmp_path), " study 1 ") == tmp_path / "study 1"
    with pytest.raises(ValueError, match="not a directory"):
        new_tree_dir(str(tmp_path / "missing"), "x")


@pytest.mark.parametrize(
    "name", ["", " ", ".", "..", "a/b", "/a", "../a", "..\\a", "a\\b", "C:\\a"]
)
def test_anything_but_one_folder_name_is_refused(tmp_path, name):
    with pytest.raises(ValueError, match="folder name"):
        new_tree_dir(str(tmp_path), name)
