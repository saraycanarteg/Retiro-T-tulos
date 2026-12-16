"""Summarize Semgrep JSON and fail on ERROR severity findings."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

REVIEWED_KEYS = ("path", "line", "rule_id", "context_sha256", "reason")
CONTAINER_PREFIX = "/src/"

# Load the shared trusted helper from this script's own directory (the
# materialized trust bundle), also when Python runs in isolated mode (-I).
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from safe_paths import ValidationError, allowed_roots, confine_json, confine_to_repository  # noqa: E402


def _load_json(candidate: Path, roots: tuple[str, ...]) -> object:
    safe_path = confine_json(candidate, roots)
    with open(safe_path, encoding="utf-8") as handle:
        return json.load(handle)


def load_reviewed(baseline: object) -> dict[tuple[object, ...], str]:
    if not isinstance(baseline, dict) or not isinstance(baseline.get("findings"), list):
        raise ValidationError("baseline must contain a 'findings' list")
    reviewed: dict[tuple[object, ...], str] = {}
    for index, item in enumerate(baseline["findings"]):
        if not isinstance(item, dict) or not all(key in item for key in REVIEWED_KEYS):
            raise ValidationError(f"baseline finding {index} has invalid fields")
        reviewed[(item["path"], item["line"], item["rule_id"], item["context_sha256"])] = item["reason"]
    return reviewed


def _severity(result: dict) -> str:
    return (result.get("extra", {}).get("severity") or "UNKNOWN").upper()


def _finding_path(result: dict) -> str:
    path = result.get("path", "?").replace("\\", "/")
    if path.startswith(CONTAINER_PREFIX):
        path = path.removeprefix(CONTAINER_PREFIX)
    return path


def context_hash(repository_root: Path, path: str, line: int) -> str | None:
    """Hash the source lines around a finding; None when the path escapes the repository."""
    try:
        source = confine_to_repository(repository_root, path)
    except ValidationError:
        return None
    if not os.path.isfile(source) or line <= 0:
        return ""
    with open(source, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    context = "\n".join(lines[max(0, line - 6) : min(len(lines), line + 5)])
    return hashlib.sha256(context.encode()).hexdigest()


def is_blocking(result: dict, reviewed: dict[tuple[object, ...], str], repository_root: Path) -> bool:
    path = _finding_path(result)
    line = result.get("start", {}).get("line", 0)
    rule_id = result.get("check_id", "unknown-rule")
    digest = context_hash(repository_root, path, line)
    if digest is None:
        print(f"BLOCKING: {path}:{line} {rule_id} (path outside repository)")
        return True
    reason = reviewed.get((path, line, rule_id, digest))
    if reason:
        print(f"REVIEWED ADVISORY: {path}:{line} {result['check_id']} - {reason}")
        return False
    print(f"BLOCKING: {path}:{line} {rule_id}")
    return True


def evaluate(report_path: Path, baseline_path: Path, repository_root: Path) -> int:
    roots = allowed_roots(repository_root)
    report = _load_json(report_path, roots)
    reviewed = load_reviewed(_load_json(baseline_path, roots))
    if not isinstance(report, dict) or not isinstance(report.get("results", []), list):
        raise ValidationError("Semgrep report has invalid structure")
    results = report.get("results", [])
    counts = Counter(_severity(result) for result in results)
    print("Semgrep findings: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    # Evaluate every ERROR finding (no short-circuit) so each one is reported.
    blocking = [result for result in results if _severity(result) == "ERROR" and is_blocking(result, reviewed, repository_root)]
    return 1 if blocking else 0


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: evaluate_semgrep.py REPORT.json TRUSTED_BASELINE.json", file=sys.stderr)
        return 2
    try:
        return evaluate(Path(sys.argv[1]), Path(sys.argv[2]), Path.cwd())
    # ValidationError, UnicodeDecodeError and JSONDecodeError are ValueError subclasses.
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"FAIL CLOSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
