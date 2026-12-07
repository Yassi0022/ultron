"""Tests for filesystem, write, git, script tools and resolve_safe edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from ultron.sandbox import resolve_safe
from ultron.tools.filesystem import list_directory, read_file, tree
from ultron.tools.git import GitTool
from ultron.tools.scripts import ScriptTool
from ultron.tools.write import append_file, write_file


def test_resolve_safe_edge_cases(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    sibling = tmp_path / "workspace_evil"
    sibling.mkdir()
    nested = root / "sub" / "file.txt"
    nested.parent.mkdir(parents=True)
    nested.write_text("ok", encoding="utf-8")

    assert resolve_safe(root, ".") == root.resolve()
    assert resolve_safe(root, "sub/file.txt") == nested.resolve()

    with pytest.raises(PermissionError):
        resolve_safe(root, "sub/../../outside.txt")

    with pytest.raises(PermissionError):
        resolve_safe(root, sibling / "secret.txt")


def test_list_directory_returns_ok_dict_and_handles_errors(tmp_path: Path) -> None:
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "a_dir").mkdir()

    res = list_directory(".", root=tmp_path)
    assert res["ok"] is True
    assert [e["name"] for e in res["entries"]] == ["a_dir", "b.txt"]

    not_dir = list_directory("b.txt", root=tmp_path)
    assert not_dir["ok"] is False
    assert "error" in not_dir

    traversal = list_directory("../outside", root=tmp_path)
    assert traversal["ok"] is False
    assert "error" in traversal


def test_read_file_returns_ok_dict_truncation_and_errors(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("ciao è un test", encoding="utf-8")

    res = read_file("notes.txt", root=tmp_path)
    assert res["ok"] is True
    assert res["content"] == "ciao è un test"
    assert res["truncated"] is False

    truncated = read_file("notes.txt", root=tmp_path, max_bytes=6)
    assert truncated["ok"] is True
    assert truncated["truncated"] is True
    assert truncated["content"] == "ciao "

    missing = read_file("missing.txt", root=tmp_path)
    assert missing["ok"] is False
    assert "error" in missing

    binary = tmp_path / "bin.dat"
    binary.write_bytes(b"\x00\x01\x02")
    bin_res = read_file("bin.dat", root=tmp_path)
    assert bin_res["ok"] is False
    assert "binario" in bin_res["error"]

    traversal = read_file("../secret.txt", root=tmp_path)
    assert traversal["ok"] is False


def test_tree_returns_ok_dict_depth_and_errors(tmp_path: Path) -> None:
    (tmp_path / "dir1" / "dir2").mkdir(parents=True)
    (tmp_path / "dir1" / "a.txt").write_text("1", encoding="utf-8")
    (tmp_path / "dir1" / "dir2" / "b.txt").write_text("2", encoding="utf-8")

    shallow = tree(".", root=tmp_path, depth=1)
    assert shallow["ok"] is True
    assert shallow["entries"] == [{"path": "dir1", "type": "directory"}]

    deeper = tree(".", root=tmp_path, depth=2)
    assert deeper["ok"] is True
    paths = [item["path"] for item in deeper["entries"]]
    assert "dir1/a.txt" in paths
    assert "dir1/dir2" in paths
    assert "dir1/dir2/b.txt" not in paths

    bad_depth = tree(".", root=tmp_path, depth=-1)
    assert bad_depth["ok"] is False

    traversal = tree("..", root=tmp_path)
    assert traversal["ok"] is False


def test_write_and_append_file_return_ok_dicts(tmp_path: Path) -> None:
    created = write_file("sub/doc.txt", "prima riga\n", root=tmp_path)
    assert created["ok"] is True
    assert created["created"] is True

    blocked = write_file("sub/doc.txt", "nuova", root=tmp_path, overwrite=False)
    assert blocked["ok"] is False
    assert "overwrite=True" in blocked["error"]

    overwritten = write_file("sub/doc.txt", "sovrascritto\n", root=tmp_path, overwrite=True)
    assert overwritten["ok"] is True
    assert overwritten["created"] is False

    appended = append_file("sub/doc.txt", "seconda riga\n", root=tmp_path)
    assert appended["ok"] is True
    assert (tmp_path / "sub" / "doc.txt").read_text(encoding="utf-8") == "sovrascritto\nseconda riga\n"

    escaped = write_file("../escape.txt", "no", root=tmp_path)
    assert escaped["ok"] is False


def test_git_tool_and_script_tool_return_error_dicts_instead_of_raising(tmp_path: Path) -> None:
    git_tool = GitTool(tmp_path)
    assert git_tool.run([])["ok"] is False
    assert git_tool.run(["rebase"])["ok"] is False
    assert git_tool.run(["status", "--force"])["ok"] is False
    assert git_tool.run(["push"])["ok"] is False

    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "ok.py").write_text("print('ciao')\n", encoding="utf-8")

    script_tool = ScriptTool(scripts_dir, ["ok.py"])
    denied = script_tool.run("blocked.py", confirmed=True)
    assert denied["ok"] is False
    assert "error" in denied

    unconfirmed = script_tool.run("ok.py", confirmed=False)
    assert unconfirmed["ok"] is False
    assert "error" in unconfirmed

    executed = script_tool.run("ok.py", confirmed=True)
    assert executed["ok"] is True
    assert "ciao" in str(executed["stdout"])
