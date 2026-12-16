"""Unit tests for exact Trivy exception handling and fail-closed input validation."""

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

import safe_paths
from evaluate_trivy import ValidationError, evaluate, main


class TrivyEvaluatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        temporary_root = Path(self.temp.name)
        self.root = temporary_root / "repo"
        self.root.mkdir()
        (self.root / "frontend").mkdir()
        self.dockerfile = self.root / "frontend" / "Dockerfile"
        self.dockerfile.write_text("FROM nginx:stable\n", encoding="utf-8")
        self.digest = hashlib.sha256(self.dockerfile.read_bytes()).hexdigest()
        self.baseline_path = temporary_root / "trusted-baseline.json"
        self.output_path = temporary_root / "sanitized.json"
        self.report_path = temporary_root / "report.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def baseline(self, entries: list[dict[str, str]] | None = None) -> None:
        self.baseline_path.write_text(json.dumps({
            "policy": "Reviewed exact Dockerfile finding",
            "findings": entries or [],
        }), encoding="utf-8")

    def misconfiguration(self, *, target: str = "frontend/Dockerfile", status: str = "EXCEPTION") -> dict:
        return {
            "SchemaVersion": 2,
            "Results": [{"Target": target, "Misconfigurations": [{
                "ID": "DS-0002", "Title": "non-root user", "Severity": "HIGH", "Status": status,
            }]}],
        }

    def run_report(self, report: dict) -> int:
        self.report_path.write_text(json.dumps(report), encoding="utf-8")
        return evaluate(self.output_path, self.baseline_path, [self.report_path], self.root)

    def exact_exception(self, **changes: str) -> dict[str, str]:
        entry = {
            "target": "frontend/Dockerfile", "id": "DS-0002", "severity": "HIGH",
            "file_sha256": self.digest, "reason": "Inspected upstream image runs as UID 101.",
        }
        entry.update(changes)
        return entry

    def test_authorized_exact_exception_is_advisory_and_reported(self) -> None:
        self.baseline([self.exact_exception()])
        self.assertEqual(self.run_report(self.misconfiguration()), 0)
        report = json.loads(self.output_path.read_text(encoding="utf-8"))
        finding = report["reports"][0]["results"][0]["findings"][0]
        self.assertEqual(finding["status"], "EXCEPTION")

    def test_exception_with_changed_hash_blocks(self) -> None:
        self.baseline([self.exact_exception(file_sha256="0" * 64)])
        self.assertEqual(self.run_report(self.misconfiguration()), 1)

    def test_exception_for_another_file_blocks(self) -> None:
        self.baseline([self.exact_exception(target="backend/Dockerfile")])
        self.assertEqual(self.run_report(self.misconfiguration()), 1)

    def test_unauthorized_exception_blocks_even_for_low_severity(self) -> None:
        self.baseline([])
        report = self.misconfiguration()
        report["Results"][0]["Misconfigurations"][0]["Severity"] = "LOW"
        self.assertEqual(self.run_report(report), 1)

    def test_new_critical_vulnerability_blocks(self) -> None:
        self.baseline([])
        report = {"Results": [{"Target": "image", "Vulnerabilities": [{
            "VulnerabilityID": "CVE-TEST", "PkgName": "openssl", "InstalledVersion": "1",
            "FixedVersion": "2", "Severity": "CRITICAL",
        }]}]}
        self.assertEqual(self.run_report(report), 1)

    def test_manipulated_baseline_with_duplicate_authorization_fails_closed(self) -> None:
        entry = self.exact_exception()
        self.baseline([entry, entry])
        with self.assertRaises(ValidationError):
            evaluate(self.output_path, self.baseline_path, [self.report_path], self.root)

    def test_pr_tree_baseline_cannot_be_used_as_trusted_policy(self) -> None:
        candidate = self.root / "trivy-reviewed-findings.json"
        candidate.write_text(json.dumps({"policy": "PR controlled", "findings": [self.exact_exception()]}), encoding="utf-8")
        with self.assertRaises(ValidationError):
            evaluate(self.output_path, candidate, [self.report_path], self.root)

    def test_baseline_read_error_fails_closed(self) -> None:
        with self.assertRaises(ValidationError):
            evaluate(self.output_path, self.root / "missing.json", [self.report_path], self.root)

    def test_missing_trusted_baseline_outside_repository_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValidationError, "cannot read valid JSON"):
            evaluate(self.output_path, self.baseline_path, [self.report_path], self.root)

    # --- normal behaviour preserved by the refactor -----------------------

    def test_clean_report_passes_and_writes_sanitized_output(self) -> None:
        self.baseline([])
        self.assertEqual(self.run_report({"Results": [{"Target": "image", "Vulnerabilities": [{
            "VulnerabilityID": "CVE-LOW", "PkgName": "zlib", "Severity": "LOW",
        }]}]}), 0)
        report = json.loads(self.output_path.read_text(encoding="utf-8"))
        self.assertEqual(report["policy"], "block HIGH/CRITICAL and any secret finding")
        self.assertEqual(report["reports"][0]["results"][0]["findings"][0]["id"], "CVE-LOW")

    def test_unknown_severity_vulnerability_blocks(self) -> None:
        self.baseline([])
        self.assertEqual(self.run_report({"Results": [{"Target": "image", "Vulnerabilities": [{
            "VulnerabilityID": "CVE-UNKNOWN",
        }]}]}), 1)

    def test_pass_and_not_applicable_misconfigurations_are_skipped(self) -> None:
        self.baseline([])
        for status in ("PASS", "NOT_APPLICABLE"):
            with self.subTest(status=status):
                self.assertEqual(self.run_report(self.misconfiguration(status=status)), 0)

    def test_failed_high_misconfiguration_without_review_blocks(self) -> None:
        self.baseline([])
        self.assertEqual(self.run_report(self.misconfiguration(status="FAIL")), 1)

    def test_container_prefixed_target_matches_exact_review(self) -> None:
        self.baseline([self.exact_exception()])
        self.assertEqual(self.run_report(self.misconfiguration(target="/repo/frontend/Dockerfile")), 0)

    def test_secret_blocks_and_value_is_not_copied(self) -> None:
        self.baseline([])
        self.assertEqual(self.run_report({"Results": [{"Target": ".env", "Secrets": [{
            "RuleID": "aws-access-key-id", "Title": "AWS", "Severity": "CRITICAL",
            "StartLine": 1, "EndLine": 1, "Match": "AKIA-SUPER-SECRET-VALUE",
        }]}]}), 1)
        self.assertNotIn("SUPER-SECRET", self.output_path.read_text(encoding="utf-8"))

    def test_invalid_severity_fails_closed(self) -> None:
        self.baseline([])
        with self.assertRaisesRegex(ValidationError, "invalid severity"):
            self.run_report({"Results": [{"Target": "image", "Vulnerabilities": [{"Severity": "SEVERE"}]}]})

    def test_unknown_misconfiguration_status_fails_closed(self) -> None:
        self.baseline([])
        report = self.misconfiguration(status="IGNORED")
        with self.assertRaisesRegex(ValidationError, "unknown status"):
            self.run_report(report)

    def test_non_dict_result_fails_closed(self) -> None:
        self.baseline([])
        with self.assertRaisesRegex(ValidationError, "invalid structure"):
            self.run_report({"Results": ["not-an-object"]})

    # --- path traversal through report content ----------------------------

    def test_relative_traversal_target_fails_closed_without_reading(self) -> None:
        outside = self.root.parent / "outside-Dockerfile"
        outside.write_text("FROM scratch\n", encoding="utf-8")
        self.baseline([])
        report = self.misconfiguration(target="../outside-Dockerfile")
        with patch("builtins.open", wraps=open) as opened:
            with self.assertRaisesRegex(ValidationError, "escapes repository"):
                self.run_report(report)
        read_paths = [os.path.normcase(os.path.realpath(call.args[0])) for call in opened.call_args_list]
        self.assertNotIn(os.path.normcase(os.path.realpath(outside)), read_paths)

    def test_absolute_target_outside_repository_fails_closed(self) -> None:
        self.baseline([])
        report = self.misconfiguration(target=(self.root.parent / "outside-Dockerfile").as_posix())
        with self.assertRaisesRegex(ValidationError, "escapes repository"):
            self.run_report(report)

    def test_baseline_target_with_traversal_is_rejected(self) -> None:
        self.baseline([self.exact_exception(target="../frontend/Dockerfile")])
        report = self.misconfiguration()
        with self.assertRaisesRegex(ValidationError, "repository-relative path"):
            self.run_report(report)

    # --- path traversal through command-line arguments --------------------

    def restricted_temp(self):
        allowed_tmp = self.root.parent / "allowed-tmp"
        allowed_tmp.mkdir(exist_ok=True)
        return patch.object(safe_paths.tempfile, "gettempdir", return_value=str(allowed_tmp)), \
            patch.dict(os.environ, {"RUNNER_TEMP": ""})

    def test_report_argument_outside_allowed_roots_fails_closed(self) -> None:
        self.baseline([])
        self.report_path.write_text(json.dumps({"Results": []}), encoding="utf-8")
        trusted = self.root.parent / "allowed-tmp"
        trusted.mkdir()
        baseline = trusted / "baseline.json"
        baseline.write_text(self.baseline_path.read_text(encoding="utf-8"), encoding="utf-8")
        temp_patch, env_patch = self.restricted_temp()
        with temp_patch, env_patch:
            with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
                evaluate(trusted / "out.json", baseline, [self.report_path], self.root)
        self.assertFalse((trusted / "out.json").exists())

    def test_output_argument_outside_allowed_roots_is_not_written(self) -> None:
        trusted = self.root.parent / "allowed-tmp"
        trusted.mkdir()
        baseline = trusted / "baseline.json"
        baseline.write_text(json.dumps({"policy": "p", "findings": []}), encoding="utf-8")
        temp_patch, env_patch = self.restricted_temp()
        with temp_patch, env_patch:
            with self.assertRaisesRegex(ValidationError, "outside the allowed directories"):
                evaluate(self.output_path, baseline, [self.report_path], self.root)
        self.assertFalse(self.output_path.exists())

    def test_output_argument_with_dotdot_escape_fails_closed(self) -> None:
        self.baseline([])
        self.report_path.write_text(json.dumps({"Results": []}), encoding="utf-8")
        escaping = self.root / ".." / ".." / ".." / "escaped-output.json"
        temp_patch, env_patch = self.restricted_temp()
        with temp_patch, env_patch:
            with self.assertRaises(ValidationError):
                evaluate(escaping, self.baseline_path, [self.report_path], self.root)

    def test_non_json_report_argument_fails_closed(self) -> None:
        self.baseline([])
        with self.assertRaisesRegex(ValidationError, "expected a .json file"):
            evaluate(self.output_path, self.baseline_path, [self.dockerfile], self.root)

    # --- command-line wrapper ---------------------------------------------

    def test_main_rejects_wrong_argument_count(self) -> None:
        with patch("sys.argv", ["evaluate_trivy.py", "out.json", "baseline.json"]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 2)

    def test_main_fails_closed_on_argument_outside_allowed_roots(self) -> None:
        self.baseline([])
        temp_patch, env_patch = self.restricted_temp()
        argv = ["evaluate_trivy.py", str(self.output_path), str(self.baseline_path), str(self.report_path)]
        with patch("sys.argv", argv), temp_patch, env_patch, contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(), 2)
        self.assertIn("FAIL CLOSED", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
