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



def test_agent_tools_do_not_expose_command_execution(tmp_path: Path):
    from backend.workspace import TOOL_DEFINITIONS

    names = {item["function"]["name"] for item in TOOL_DEFINITIONS}
    assert "run_command" not in names
    with pytest.raises(WorkspaceError, match="unavailable in V1"):
        Workspace(tmp_path).run_command(["python", "-c", "print('unsafe')"])


def test_reject_symlinked_workspace_paths(tmp_path: Path):
    workspace_root = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace_root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    (workspace_root / "link").symlink_to(outside, target_is_directory=True)

    workspace = Workspace(workspace_root)
    with pytest.raises(WorkspaceError):
        workspace.read_file("link/secret.txt")
    with pytest.raises(WorkspaceError):
        workspace.write_file("link/new.txt", "blocked")
