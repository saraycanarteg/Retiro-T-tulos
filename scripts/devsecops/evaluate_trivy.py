"""Sanitize Trivy JSON reports and enforce the repository's severity policy."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

BLOCKING_SEVERITIES = {"HIGH", "CRITICAL"}
ALLOWED_SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
ALLOWED_BASELINE_KEYS = {"policy", "findings"}
ALLOWED_FINDING_KEYS = {"target", "id", "severity", "file_sha256", "reason"}
EVALUATED_MISCONFIG_STATUSES = {"FAIL", "EXCEPTION"}
SKIPPED_MISCONFIG_STATUSES = {"PASS", "NOT_APPLICABLE"}
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
CONTAINER_PREFIX = "/repo/"

# Load the shared trusted helper from this script's own directory (the
# materialized trust bundle), also when Python runs in isolated mode (-I).
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from safe_paths import ValidationError, allowed_roots, confine_json, confine_to_repository  # noqa: E402


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_json(safe_path: str) -> object:
    try:
        with open(safe_path, encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=_strict_object)
    except (OSError, ValueError) as exc:
        # ValueError covers ValidationError, UnicodeDecodeError and JSONDecodeError.
        raise ValidationError(f"cannot read valid JSON from {safe_path}: {exc}") from exc


def _non_empty_strings(*values: object) -> bool:
    return all(isinstance(value, str) and value.strip() for value in values)


def _baseline_entry(index: int, entry: object) -> tuple[tuple[str, str, str, str], str]:
    if not isinstance(entry, dict) or set(entry) != ALLOWED_FINDING_KEYS:
        raise ValidationError(f"baseline finding {index} has invalid fields")
    target, finding_id, severity, file_hash, reason = (
        entry["target"], entry["id"], entry["severity"], entry["file_sha256"], entry["reason"],
    )
    if not _non_empty_strings(target, finding_id, severity, file_hash, reason):
        raise ValidationError(f"baseline finding {index} has empty or non-string fields")
    normalized = target.replace("\\", "/")
    if normalized.startswith("/") or ".." in Path(normalized).parts:
        raise ValidationError(f"baseline finding {index} target must be a repository-relative path")
    severity = severity.upper()
    if severity not in BLOCKING_SEVERITIES:
        raise ValidationError(f"baseline finding {index} may only authorize HIGH or CRITICAL")
    if not SHA256_PATTERN.fullmatch(file_hash):
        raise ValidationError(f"baseline finding {index} has invalid SHA-256")
    return (normalized, finding_id, severity, file_hash), reason


def load_baseline(safe_path: str) -> dict[tuple[str, str, str, str], str]:
    data = _load_json(safe_path)
    if not isinstance(data, dict) or set(data) != ALLOWED_BASELINE_KEYS:
        raise ValidationError("baseline must contain exactly 'policy' and 'findings'")
    if not isinstance(data["policy"], str) or not data["policy"].strip():
        raise ValidationError("baseline policy description is missing")
    if not isinstance(data["findings"], list):
        raise ValidationError("baseline findings must be a list")

    reviewed: dict[tuple[str, str, str, str], str] = {}
    for index, entry in enumerate(data["findings"]):
        key, reason = _baseline_entry(index, entry)
        if key in reviewed:
            raise ValidationError(f"baseline has duplicate authorization for {key[0]}:{key[1]}")
        reviewed[key] = reason
    return reviewed


def _severity(raw: dict, kind: str) -> str:
    severity = (raw.get("Severity") or "UNKNOWN").upper()
    if severity not in ALLOWED_SEVERITIES:
        raise ValidationError(f"Trivy {kind} has invalid severity: {severity}")
    return severity


def _require_dict(value: object, description: str, report_path: Path) -> dict:
    if not isinstance(value, dict):
        raise ValidationError(f"Trivy {description} has invalid structure: {report_path}")
    return value


@dataclass
class _Evaluation:
    root: Path
    reviewed: dict[tuple[str, str, str, str], str]
    severity_counts: Counter[str] = field(default_factory=Counter)
    blockers: list[str] = field(default_factory=list)
    secrets_found: int = 0

    def vulnerability(self, target: str, vuln: dict) -> dict[str, object]:
        severity = _severity(vuln, "vulnerability")
        self.severity_counts[f"vulnerability:{severity}"] += 1
        if severity in BLOCKING_SEVERITIES or severity == "UNKNOWN":
            self.blockers.append(f"{target}: {vuln.get('VulnerabilityID', 'unknown')} ({severity})")
        return {
            "type": "vulnerability", "id": vuln.get("VulnerabilityID"),
            "package": vuln.get("PkgName"), "installed_version": vuln.get("InstalledVersion"),
            "fixed_version": vuln.get("FixedVersion"), "severity": severity,
        }

    def target_file_hash(self, target: str) -> tuple[str, str]:
        normalized_target = target.replace("\\", "/")
        if normalized_target.startswith(CONTAINER_PREFIX):
            normalized_target = normalized_target.removeprefix(CONTAINER_PREFIX)
        try:
            source = confine_to_repository(self.root, normalized_target)
        except ValidationError as exc:
            raise ValidationError(f"Trivy target escapes repository: {target}") from exc
        if not os.path.isfile(source):
            return normalized_target, ""
        with open(source, "rb") as handle:
            return normalized_target, hashlib.sha256(handle.read()).hexdigest()

    def misconfiguration(self, target: str, misconfig: dict) -> dict[str, object] | None:
        status = (misconfig.get("Status") or "FAIL").upper()
        if status in SKIPPED_MISCONFIG_STATUSES:
            return None
        if status not in EVALUATED_MISCONFIG_STATUSES:
            raise ValidationError(f"Trivy misconfiguration has unknown status: {status}")
        severity = _severity(misconfig, "misconfiguration")
        self.severity_counts[f"misconfiguration:{severity}"] += 1
        normalized_target, file_hash = self.target_file_hash(target)
        finding_id = misconfig.get("ID")
        if not isinstance(finding_id, str) or not finding_id:
            raise ValidationError(f"Trivy misconfiguration is missing ID: {target}")
        exception = self.reviewed.get((normalized_target, finding_id, severity, file_hash))
        if exception:
            print(f"REVIEWED ADVISORY: {normalized_target}: {finding_id} - {exception}")
        elif status == "EXCEPTION":
            self.blockers.append(f"{target}: unauthorized EXCEPTION for {finding_id} ({severity})")
        elif severity in BLOCKING_SEVERITIES or severity == "UNKNOWN":
            self.blockers.append(f"{target}: {finding_id} ({severity})")
        return {
            "type": "misconfiguration", "id": finding_id,
            "title": misconfig.get("Title"), "severity": severity, "status": status,
        }

    def secret(self, target: str, secret: dict) -> dict[str, object]:
        self.secrets_found += 1
        severity = (secret.get("Severity") or "UNKNOWN").upper()
        self.severity_counts[f"secret:{severity}"] += 1
        self.blockers.append(f"{target}: secret rule {secret.get('RuleID', 'unknown')}")
        # Only metadata is kept: the secret value ("Match"/"Code") is never copied.
        return {
            "type": "secret", "id": secret.get("RuleID"), "title": secret.get("Title"),
            "severity": severity, "start_line": secret.get("StartLine"), "end_line": secret.get("EndLine"),
        }

    def result(self, raw: object, report_path: Path) -> dict[str, object] | None:
        result = _require_dict(raw, "result", report_path)
        target = result.get("Target", "unknown")
        if not isinstance(target, str):
            raise ValidationError(f"Trivy target is not a string: {report_path}")
        findings: list[dict[str, object]] = []
        for vuln in result.get("Vulnerabilities") or []:
            findings.append(self.vulnerability(target, _require_dict(vuln, "vulnerability", report_path)))
        for misconfig in result.get("Misconfigurations") or []:
            finding = self.misconfiguration(target, _require_dict(misconfig, "misconfiguration", report_path))
            if finding is not None:
                findings.append(finding)
        for secret in result.get("Secrets") or []:
            findings.append(self.secret(target, _require_dict(secret, "secret", report_path)))
        return {"target": target, "findings": findings} if findings else None

    def report(self, report_path: Path, safe_path: str) -> dict[str, object]:
        report = _load_json(safe_path)
        if not isinstance(report, dict) or not isinstance(report.get("Results", []), list):
            raise ValidationError(f"Trivy report has invalid structure: {report_path}")
        safe_results = []
        for raw in report.get("Results") or []:
            item = self.result(raw, report_path)
            if item is not None:
                safe_results.append(item)
        return {"source": report_path.name, "results": safe_results}

    def print_summary(self) -> None:
        summary = ", ".join(f"{key}={value}" for key, value in sorted(self.severity_counts.items()))
        print("Trivy findings: " + (summary or "none"))
        if self.secrets_found:
            print(f"Blocking: {self.secrets_found} secret finding(s); values omitted from summary and sanitized report.")
        for blocker in self.blockers:
            print(f"BLOCKING: {blocker}")


def _trusted_baseline_path(baseline_path: Path, root: Path, roots: tuple[str, ...]) -> str:
    try:
        baseline_path.resolve().relative_to(root)
    except ValueError:
        return confine_json(baseline_path, roots)
    raise ValidationError("trusted baseline must be materialized outside the checked-out repository")


def evaluate(output_path: Path, baseline_path: Path, report_paths: list[Path], repository_root: Path) -> int:
    root = repository_root.resolve()
    roots = allowed_roots(root)
    state = _Evaluation(root=root, reviewed=load_baseline(_trusted_baseline_path(baseline_path, root, roots)))
    safe_output = confine_json(output_path, roots)
    safe_report = {
        "reports": [state.report(path, confine_json(path, roots)) for path in report_paths],
        "policy": "block HIGH/CRITICAL and any secret finding",
    }
    with open(safe_output, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(safe_report, indent=2) + "\n")
    state.print_summary()
    return 1 if state.blockers else 0


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: evaluate_trivy.py OUTPUT.json TRUSTED_BASELINE.json INPUT.json [INPUT.json ...]", file=sys.stderr)
        return 2
    try:
        return evaluate(Path(sys.argv[1]), Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]], Path.cwd())
    except (ValidationError, OSError, UnicodeError, TypeError, AttributeError) as exc:
        print(f"FAIL CLOSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
