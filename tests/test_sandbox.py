"""Tests for safe paths and the script sandbox."""

import tempfile
import unittest
from pathlib import Path

from ultron.sandbox import is_command_allowed, resolve_safe, run_script


class SandboxTests(unittest.TestCase):
    def test_resolve_safe_accepts_file_inside_root(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            inside = root / "inside.txt"
            inside.write_text("safe", encoding="utf-8")

            self.assertEqual(resolve_safe(root, "inside.txt"), inside.resolve())

    def test_resolve_safe_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "root"
            root.mkdir()

            with self.assertRaises(PermissionError):
                resolve_safe(root, "../outside.txt")

    def test_resolve_safe_rejects_absolute_path_outside_root(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "root"
            root.mkdir()
            outside = Path(tmpdir) / "outside.txt"

            with self.assertRaises(PermissionError):
                resolve_safe(root, outside)

    def test_resolve_safe_rejects_symlink_to_outside_root(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "root"
            outside = Path(tmpdir) / "outside"
            root.mkdir()
            outside.mkdir()
            link = root / "outside-link"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"Symlinks are not supported: {error}")

            with self.assertRaises(PermissionError):
                resolve_safe(root, "outside-link")

    def test_is_command_allowed_checks_whitelisted_names(self):
        allowed = ("allowed.py",)

        self.assertTrue(is_command_allowed("allowed.py", allowed))
        self.assertFalse(is_command_allowed("blocked.py", allowed))
        self.assertFalse(is_command_allowed("../allowed.py", allowed))

    def test_run_script_rejects_non_whitelisted_script(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            scripts_dir = Path(tmpdir)
            (scripts_dir / "blocked.py").write_text("", encoding="utf-8")

            with self.assertRaises(PermissionError):
                run_script(
                    scripts_dir,
                    ("allowed.py",),
                    "blocked.py",
                    confirmed=True,
                )

    def test_run_script_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            scripts_dir = Path(tmpdir)
            (scripts_dir / "allowed.py").write_text("", encoding="utf-8")

            with self.assertRaises(PermissionError):
                run_script(scripts_dir, ("allowed.py",), "allowed.py")


if __name__ == "__main__":
    unittest.main()
