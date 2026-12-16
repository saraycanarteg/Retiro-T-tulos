"""Unit tests for exact Trivy exception handling and fail-closed input validation."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evaluate_trivy import ValidationError, evaluate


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


if __name__ == "__main__":
    unittest.main()
