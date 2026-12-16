"""Unit tests for Semgrep findings against a supplied trusted baseline."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluate_semgrep import main


class SemgrepEvaluatorTests(unittest.TestCase):
    def test_exact_trusted_baseline_advisory_and_new_error_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "sample.py"
            source.write_text("line 1\nline 2\nline 3\nline 4\nline 5\nline 6\nline 7\n", encoding="utf-8")
            context = "\n".join(source.read_text(encoding="utf-8").splitlines()[0:7])
            baseline = root / "baseline.json"
            baseline.write_text(json.dumps({"findings": [{
                "path": source.as_posix(), "line": 4, "rule_id": "test.rule",
                "context_sha256": hashlib.sha256(context.encode()).hexdigest(), "reason": "reviewed fixture",
            }]}), encoding="utf-8")
            report = root / "report.json"
            report.write_text(json.dumps({"results": [{
                "path": source.as_posix(), "start": {"line": 4}, "check_id": "test.rule",
                "extra": {"severity": "ERROR"},
            }]}), encoding="utf-8")
            with patch("sys.argv", ["evaluate_semgrep.py", str(report), str(baseline)]):
                self.assertEqual(main(), 0)
            baseline.write_text(json.dumps({"findings": []}), encoding="utf-8")
            with patch("sys.argv", ["evaluate_semgrep.py", str(report), str(baseline)]):
                self.assertEqual(main(), 1)


if __name__ == "__main__":
    unittest.main()
