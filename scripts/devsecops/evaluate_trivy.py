"""Sanitize Trivy JSON reports and enforce the repository's severity policy."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

BLOCKING_SEVERITIES = {"HIGH", "CRITICAL"}
ALLOWED_SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
ALLOWED_BASELINE_KEYS = {"policy", "findings"}
ALLOWED_FINDING_KEYS = {"target", "id", "severity", "file_sha256", "reason"}


class ValidationError(ValueError):
    """Input cannot be safely evaluated under the repository policy."""


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError) as exc:
        raise ValidationError(f"cannot read valid JSON from {path}: {exc}") from exc


def load_baseline(path: Path) -> dict[tuple[str, str, str, str], str]:
    data = _load_json(path)
    if not isinstance(data, dict) or set(data) != ALLOWED_BASELINE_KEYS:
        raise ValidationError("baseline must contain exactly 'policy' and 'findings'")
    if not isinstance(data["policy"], str) or not data["policy"].strip():
        raise ValidationError("baseline policy description is missing")
    entries = data["findings"]
    if not isinstance(entries, list):
        raise ValidationError("baseline findings must be a list")

    reviewed: dict[tuple[str, str, str, str], str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != ALLOWED_FINDING_KEYS:
            raise ValidationError(f"baseline finding {index} has invalid fields")
        target, finding_id, severity, file_hash, reason = (
            entry.get("target"), entry.get("id"), entry.get("severity"),
            entry.get("file_sha256"), entry.get("reason"),
        )
        if not all(isinstance(value, str) and value.strip() for value in (target, finding_id, severity, file_hash, reason)):
            raise ValidationError(f"baseline finding {index} has empty or non-string fields")
        normalized = target.replace("\\", "/")
        if normalized.startswith("/") or ".." in Path(normalized).parts:
            raise ValidationError(f"baseline finding {index} target must be a repository-relative path")
        severity = severity.upper()
        if severity not in BLOCKING_SEVERITIES:
            raise ValidationError(f"baseline finding {index} may only authorize HIGH or CRITICAL")
        if not re.fullmatch(r"[0-9a-f]{64}", file_hash):
            raise ValidationError(f"baseline finding {index} has invalid SHA-256")
        key = (normalized, finding_id, severity, file_hash)
        if key in reviewed:
            raise ValidationError(f"baseline has duplicate authorization for {normalized}:{finding_id}")
        reviewed[key] = reason
    return reviewed


def evaluate(output_path: Path, baseline_path: Path, report_paths: list[Path], repository_root: Path) -> int:
    root = repository_root.resolve()
    try:
        baseline_path.resolve().relative_to(root)
    except ValueError:
        pass
    else:
        raise ValidationError("trusted baseline must be materialized outside the checked-out repository")
    reviewed = load_baseline(baseline_path)
    safe_report: dict[str, object] = {"reports": [], "policy": "block HIGH/CRITICAL and any secret finding"}
    severity_counts: Counter[str] = Counter()
    blockers: list[str] = []
    secrets_found = 0

    for report_path in report_paths:
        report = _load_json(report_path)
        if not isinstance(report, dict) or not isinstance(report.get("Results", []), list):
            raise ValidationError(f"Trivy report has invalid structure: {report_path}")
        safe_results = []
        for result in report.get("Results") or []:
            if not isinstance(result, dict):
                raise ValidationError(f"Trivy result has invalid structure: {report_path}")
            target = result.get("Target", "unknown")
            if not isinstance(target, str):
                raise ValidationError(f"Trivy target is not a string: {report_path}")
            item: dict[str, object] = {"target": target, "findings": []}
            findings: list[dict[str, object]] = []

            for vuln in result.get("Vulnerabilities") or []:
                if not isinstance(vuln, dict):
                    raise ValidationError(f"Trivy vulnerability has invalid structure: {report_path}")
                severity = (vuln.get("Severity") or "UNKNOWN").upper()
                if severity not in ALLOWED_SEVERITIES:
                    raise ValidationError(f"Trivy vulnerability has invalid severity: {severity}")
                severity_counts[f"vulnerability:{severity}"] += 1
                findings.append({
                    "type": "vulnerability", "id": vuln.get("VulnerabilityID"),
                    "package": vuln.get("PkgName"), "installed_version": vuln.get("InstalledVersion"),
                    "fixed_version": vuln.get("FixedVersion"), "severity": severity,
                })
                if severity in BLOCKING_SEVERITIES or severity == "UNKNOWN":
                    blockers.append(f"{target}: {vuln.get('VulnerabilityID', 'unknown')} ({severity})")

            for misconfig in result.get("Misconfigurations") or []:
                if not isinstance(misconfig, dict):
                    raise ValidationError(f"Trivy misconfiguration has invalid structure: {report_path}")
                status = (misconfig.get("Status") or "FAIL").upper()
                if status == "PASS":
                    continue
                if status not in {"FAIL", "EXCEPTION", "NOT_APPLICABLE"}:
                    raise ValidationError(f"Trivy misconfiguration has unknown status: {status}")
                if status == "NOT_APPLICABLE":
                    continue
                severity = (misconfig.get("Severity") or "UNKNOWN").upper()
                if severity not in ALLOWED_SEVERITIES:
                    raise ValidationError(f"Trivy misconfiguration has invalid severity: {severity}")
                severity_counts[f"misconfiguration:{severity}"] += 1
                normalized_target = target.replace("\\", "/")
                if normalized_target.startswith("/repo/"):
                    normalized_target = normalized_target.removeprefix("/repo/")
                source = (root / normalized_target).resolve()
                try:
                    source.relative_to(root)
                except ValueError as exc:
                    raise ValidationError(f"Trivy target escapes repository: {target}") from exc
                file_hash = hashlib.sha256(source.read_bytes()).hexdigest() if source.is_file() else ""
                finding_id = misconfig.get("ID")
                if not isinstance(finding_id, str) or not finding_id:
                    raise ValidationError(f"Trivy misconfiguration is missing ID: {target}")
                exception = reviewed.get((normalized_target, finding_id, severity, file_hash))
                findings.append({
                    "type": "misconfiguration", "id": finding_id,
                    "title": misconfig.get("Title"), "severity": severity, "status": status,
                })
                if exception:
                    print(f"REVIEWED ADVISORY: {normalized_target}: {finding_id} - {exception}")
                elif status == "EXCEPTION":
                    blockers.append(f"{target}: unauthorized EXCEPTION for {finding_id} ({severity})")
                elif severity in BLOCKING_SEVERITIES or severity == "UNKNOWN":
                    blockers.append(f"{target}: {finding_id} ({severity})")

            for secret in result.get("Secrets") or []:
                if not isinstance(secret, dict):
                    raise ValidationError(f"Trivy secret has invalid structure: {report_path}")
                secrets_found += 1
                severity = (secret.get("Severity") or "UNKNOWN").upper()
                severity_counts[f"secret:{severity}"] += 1
                findings.append({
                    "type": "secret", "id": secret.get("RuleID"), "title": secret.get("Title"),
                    "severity": severity, "start_line": secret.get("StartLine"), "end_line": secret.get("EndLine"),
                })
                blockers.append(f"{target}: secret rule {secret.get('RuleID', 'unknown')}")

            if findings:
                item["findings"] = findings
                safe_results.append(item)
        safe_report["reports"].append({"source": report_path.name, "results": safe_results})

    output_path.write_text(json.dumps(safe_report, indent=2) + "\n", encoding="utf-8")
    print("Trivy findings: " + (", ".join(f"{key}={value}" for key, value in sorted(severity_counts.items())) or "none"))
    if secrets_found:
        print(f"Blocking: {secrets_found} secret finding(s); values omitted from summary and sanitized report.")
    for blocker in blockers:
        print(f"BLOCKING: {blocker}")
    return 1 if blockers else 0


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
