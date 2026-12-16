"""Summarize Semgrep JSON and fail on ERROR severity findings."""

from __future__ import annotations

import json
import hashlib
import sys
from collections import Counter
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: evaluate_semgrep.py REPORT.json TRUSTED_BASELINE.json", file=sys.stderr)
        return 2

    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    baseline = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    reviewed = {
        (item["path"], item["line"], item["rule_id"], item["context_sha256"]): item["reason"]
        for item in baseline["findings"]
    }
    results = report.get("results", [])
    counts = Counter(
        (result.get("extra", {}).get("severity") or "UNKNOWN").upper()
        for result in results
    )
    print("Semgrep findings: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    blocking = []
    for result in results:
        if (result.get("extra", {}).get("severity") or "").upper() != "ERROR":
            continue
        path = result.get("path", "?").replace("\\", "/")
        if path.startswith("/src/"):
            path = path.removeprefix("/src/")
        line = result.get("start", {}).get("line", 0)
        source = Path(path)
        if not source.is_absolute():
            source = Path.cwd() / source
        context_hash = ""
        if source.is_file() and line > 0:
            lines = source.read_text(encoding="utf-8").splitlines()
            context = "\n".join(lines[max(0, line - 6) : min(len(lines), line + 5)])
            context_hash = hashlib.sha256(context.encode()).hexdigest()
        finding_key = (path, line, result.get("check_id", "unknown-rule"), context_hash)
        reason = reviewed.get(finding_key)
        if reason:
            print(f"REVIEWED ADVISORY: {path}:{line} {result['check_id']} - {reason}")
        else:
            print(f"BLOCKING: {path}:{line} {result.get('check_id', 'unknown-rule')}")
            blocking.append(result)
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
