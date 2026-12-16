"""Unit tests for Semgrep findings against a supplied trusted baseline."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluate_semgrep
from evaluate_semgrep import ValidationError, evaluate, main

SOURCE_TEXT = "line 1\nline 2\nline 3\nline 4\nline 5\nline 6\nline 7\n"


def context_sha(text: str = SOURCE_TEXT, line: int = 4) -> str:
    lines = text.splitlines()
    context = "\n".join(lines[max(0, line - 6) : min(len(lines), line + 5)])
    return hashlib.sha256(context.encode()).hexdigest()


class SemgrepEvaluatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.root = self.workspace / "repo"
        self.root.mkdir()
        (self.root / "sample.py").write_text(SOURCE_TEXT, encoding="utf-8")
        self.trusted = self.workspace / "trusted"
        self.trusted.mkdir()
        self.baseline_path = self.trusted / "baseline.json"
        self.report_path = self.workspace / "report.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def baseline(self, *entries: dict[str, object]) -> None:
        self.baseline_path.write_text(json.dumps({"policy": "test", "findings": list(entries)}), encoding="utf-8")

    def entry(self, path: str = "sample.py", digest: str | None = None) -> dict[str, object]:
        return {
            "path": path, "line": 4, "rule_id": "test.rule",
            "context_sha256": digest or context_sha(), "reason": "reviewed fixture",
        }

    def report(self, path: str = "sample.py", severity: str = "ERROR") -> None:
        self.report_path.write_text(json.dumps({"results": [{
            "path": path, "start": {"line": 4}, "check_id": "test.rule", "extra": {"severity": severity},
        }]}), encoding="utf-8")

    def run_evaluate(self) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = evaluate(self.report_path, self.baseline_path, self.root)
        return code, output.getvalue()

    # --- normal behaviour -------------------------------------------------

    def test_exact_trusted_baseline_is_advisory(self) -> None:
        self.baseline(self.entry())
        self.report()
        self.assertEqual(self.run_evaluate()[0], 0)

    def test_new_error_without_baseline_blocks(self) -> None:
        self.baseline()
        self.report()
        self.assertEqual(self.run_evaluate()[0], 1)

    def test_changed_source_context_blocks(self) -> None:
        self.baseline(self.entry(digest="0" * 64))
        self.report()
        self.assertEqual(self.run_evaluate()[0], 1)

    def test_container_prefix_is_stripped_and_matched(self) -> None:
        self.baseline(self.entry())
        self.report("/src/sample.py")
        self.assertEqual(self.run_evaluate()[0], 0)

    def test_non_error_findings_do_not_block(self) -> None:
        self.baseline()
        self.report(severity="WARNING")
        code, output = self.run_evaluate()
        self.assertEqual(code, 0)
        self.assertIn("WARNING=1", output)

    def test_main_uses_working_directory_as_repository_root(self) -> None:
        self.baseline(self.entry())
        self.report()
        previous = Path.cwd()
        os.chdir(self.root)
        try:
            with patch("sys.argv", ["evaluate_semgrep.py", str(self.report_path), str(self.baseline_path)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)
        finally:
            os.chdir(previous)

    # --- path traversal through report content ----------------------------

    def test_relative_traversal_in_report_path_blocks_without_reading_file(self) -> None:
        outside = self.workspace / "outside.py"
        outside.write_text(SOURCE_TEXT, encoding="utf-8")
        # Even an entry that would match the outside file's context hash must not authorize it.
        self.baseline(self.entry("../outside.py"))
        self.report("../outside.py")
        with patch("builtins.open", wraps=open) as opened:
            code, output = self.run_evaluate()
        self.assertEqual(code, 1)
        self.assertIn("path outside repository", output)
        read_paths = [os.path.normcase(os.path.realpath(call.args[0])) for call in opened.call_args_list]
        self.assertNotIn(os.path.normcase(os.path.realpath(outside)), read_paths)

    def test_absolute_path_outside_repository_blocks(self) -> None:
        outside = self.workspace / "outside.py"
        outside.write_text(SOURCE_TEXT, encoding="utf-8")
        self.baseline(self.entry(outside.as_posix()))
        self.report(outside.as_posix())
        code, output = self.run_evaluate()
        self.assertEqual(code, 1)
        self.assertIn("path outside repository", output)

    # --- path traversal through command-line arguments --------------------

    def test_report_argument_outside_allowed_roots_fails_closed(self) -> None:
        allowed_tmp = self.workspace / "allowed-tmp"
        allowed_tmp.mkdir()
        self.baseline()
        self.report()
        with patch.object(evaluate_semgrep.tempfile, "gettempdir", return_value=str(allowed_tmp)), \
                patch.dict(os.environ, {"RUNNER_TEMP": ""}):
            with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
                evaluate(self.report_path, self.baseline_path, self.root)

    def test_report_argument_with_dotdot_escape_fails_closed(self) -> None:
        self.baseline()
        self.report()
        escaping = self.root / ".." / ".." / ".." / "report.json"
        with patch.object(evaluate_semgrep.tempfile, "gettempdir", return_value=str(self.root)), \
                patch.dict(os.environ, {"RUNNER_TEMP": ""}):
            with self.assertRaises(ValidationError):
                evaluate(escaping, self.baseline_path, self.root)

    def test_non_json_argument_fails_closed(self) -> None:
        self.baseline()
        source = self.root / "sample.py"
        with self.assertRaisesRegex(ValidationError, "expected a .json file"):
            evaluate(source, self.baseline_path, self.root)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlink_argument_escaping_allowed_roots_fails_closed(self) -> None:
        allowed_tmp = self.workspace / "allowed-tmp"
        allowed_tmp.mkdir()
        self.baseline()
        self.report()
        link = self.root / "report.json"
        try:
            os.symlink(self.report_path, link)
        except OSError:
            self.skipTest("symlink creation not permitted")
        with patch.object(evaluate_semgrep.tempfile, "gettempdir", return_value=str(allowed_tmp)), \
                patch.dict(os.environ, {"RUNNER_TEMP": ""}):
            with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
                evaluate(link, self.baseline_path, self.root)

    # --- invalid arguments and malformed input ----------------------------

    def test_main_rejects_wrong_argument_count(self) -> None:
        with patch("sys.argv", ["evaluate_semgrep.py", "only-one.json"]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 2)

    def test_main_fails_closed_on_malformed_baseline(self) -> None:
        self.baseline_path.write_text(json.dumps({"findings": [{"path": "sample.py"}]}), encoding="utf-8")
        self.report()
        with patch("sys.argv", ["evaluate_semgrep.py", str(self.report_path), str(self.baseline_path)]), \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(), 2)
        self.assertIn("FAIL CLOSED", errors.getvalue())

    def test_main_fails_closed_on_argument_outside_allowed_roots(self) -> None:
        allowed_tmp = self.workspace / "allowed-tmp"
        allowed_tmp.mkdir()
        self.baseline()
        self.report()
        with patch("sys.argv", ["evaluate_semgrep.py", str(self.report_path), str(self.baseline_path)]), \
                patch.object(evaluate_semgrep.tempfile, "gettempdir", return_value=str(allowed_tmp)), \
                patch.dict(os.environ, {"RUNNER_TEMP": ""}), \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(), 2)
        self.assertIn("outside the allowed directories", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
