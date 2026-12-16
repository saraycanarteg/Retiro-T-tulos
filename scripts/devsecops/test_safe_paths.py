"""Unit tests for the shared path confinement used by the trusted evaluators."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from safe_paths import ValidationError, allowed_roots, confine_json, confine_path, confine_to_repository


def canonical(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


class SafePathsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.root = self.workspace / "repo"
        self.root.mkdir()
        self.roots = (canonical(self.root),)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_path_inside_root_is_returned_canonical(self) -> None:
        candidate = self.root / "reports" / "trivy.json"
        self.assertEqual(confine_json(candidate, self.roots), canonical(candidate))

    def test_dotdot_escape_is_rejected(self) -> None:
        candidate = self.root / ".." / "outside.json"
        with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
            confine_json(candidate, self.roots)

    def test_sibling_directory_sharing_the_root_prefix_is_rejected(self) -> None:
        # "<tmp>/repo-evil" starts with the string "<tmp>/repo" but is not inside it.
        candidate = self.workspace / "repo-evil" / "report.json"
        with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
            confine_json(candidate, self.roots)

    def test_root_itself_is_not_an_accepted_file(self) -> None:
        candidate = str(self.root)
        with self.assertRaises(ValidationError):
            confine_path(candidate, self.roots)

    def test_wrong_suffix_is_rejected(self) -> None:
        candidate = self.root / "report.py"
        with self.assertRaisesRegex(ValidationError, "expected a .json file"):
            confine_json(candidate, self.roots)

    def test_repository_relative_path_is_accepted(self) -> None:
        expected = canonical(self.root / "frontend" / "Dockerfile")
        self.assertEqual(confine_to_repository(self.root, "frontend/Dockerfile"), expected)

    def test_repository_escape_and_absolute_paths_are_rejected(self) -> None:
        outside = (self.workspace / "outside").as_posix()
        for relative in ("../outside", "frontend/../../outside", outside):
            with self.subTest(relative=relative):
                with self.assertRaises(ValidationError):
                    confine_to_repository(self.root, relative)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlink_pointing_outside_root_is_rejected(self) -> None:
        target = self.workspace / "secret.json"
        target.write_text("{}", encoding="utf-8")
        link = self.root / "link.json"
        try:
            os.symlink(target, link)
        except OSError:
            self.skipTest("symlink creation not permitted")
        with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
            confine_json(link, self.roots)

    def test_allowed_roots_include_repository_temp_and_runner_temp(self) -> None:
        runner = self.workspace / "runner-temp"
        runner.mkdir()
        with patch.dict(os.environ, {"RUNNER_TEMP": str(runner)}), \
                patch.object(tempfile, "gettempdir", return_value=str(self.workspace)):
            roots = allowed_roots(self.root)
        self.assertEqual(roots, (canonical(self.root), canonical(self.workspace), canonical(runner)))

    def test_empty_runner_temp_is_ignored(self) -> None:
        with patch.dict(os.environ, {"RUNNER_TEMP": ""}), \
                patch.object(tempfile, "gettempdir", return_value=str(self.workspace)):
            roots = allowed_roots(self.root)
        self.assertEqual(roots, (canonical(self.root), canonical(self.workspace)))


if __name__ == "__main__":
    unittest.main()
