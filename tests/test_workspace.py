from pathlib import Path

import pytest

from backend.workspace import Workspace, WorkspaceError


def test_write_and_read_file(tmp_path: Path):
    workspace = Workspace(tmp_path)
    workspace.write_file("src/example.py", "print('hello')\n")
    assert workspace.read_file("src/example.py") == "print('hello')\n"
    assert "src/example.py" in workspace.list_files()


def test_reject_path_traversal(tmp_path: Path):
    workspace = Workspace(tmp_path / "workspace")
    with pytest.raises(WorkspaceError):
        workspace.write_file("../outside.txt", "no")


def test_missing_file(tmp_path: Path):
    workspace = Workspace(tmp_path)
    with pytest.raises(WorkspaceError):
        workspace.read_file("missing.py")
