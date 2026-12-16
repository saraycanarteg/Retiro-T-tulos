"""Materialize the complete DevSecOps trust bundle from a trusted base commit."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

TRUSTED_FILES = (
    "scripts/devsecops/prepare_trusted_policy.py",
    "scripts/devsecops/evaluate_semgrep.py",
    "scripts/devsecops/evaluate_trivy.py",
    ".gitleaks.toml",
    "scripts/devsecops/semgrep-reviewed-findings.json",
    "scripts/devsecops/trivy-reviewed-findings.json",
)
INTEGRITY_MANIFEST = "scripts/devsecops/trusted-policy.sha256.json"


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values: dict[str, object] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"duplicate manifest key: {key}")
        values[key] = value
    return values


def materialize_trusted_policy(base_sha: str, output_dir: Path, repository_root: Path) -> None:
    root = repository_root.resolve()
    if output_dir.is_symlink():
        raise ValueError("trusted policy output directory must not be a symlink")
    output = output_dir.resolve()
    if output == root or root in output.parents:
        raise ValueError("trusted policy output must be outside the checked-out repository")
    if output.exists() and any(output.iterdir()):
        raise ValueError("trusted policy output directory must be empty")

    if not base_sha or set(base_sha) == {"0"}:
        base_sha = subprocess.run(
            ["git", "rev-parse", "HEAD^"], cwd=root, check=True,
            capture_output=True, text=True,
        ).stdout.strip()
    verified_sha = subprocess.run(
        ["git", "rev-parse", "--verify", f"{base_sha}^{{commit}}"], cwd=root,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    manifest_bytes = subprocess.run(
        ["git", "show", f"{verified_sha}:{INTEGRITY_MANIFEST}"], cwd=root,
        check=True, capture_output=True,
    ).stdout
    try:
        manifest = json.loads(manifest_bytes, object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("trusted policy integrity manifest is invalid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != {"files"} or not isinstance(manifest["files"], dict):
        raise ValueError("trusted policy integrity manifest has invalid structure")
    if set(manifest["files"]) != set(TRUSTED_FILES):
        raise ValueError("trusted policy integrity manifest does not cover the exact trusted file set")

    contents: dict[str, bytes] = {}
    for repo_path in TRUSTED_FILES:
        content = subprocess.run(
            ["git", "show", f"{verified_sha}:{repo_path}"], cwd=root,
            check=True, capture_output=True,
        ).stdout
        expected = manifest["files"][repo_path]
        actual = hashlib.sha256(content).hexdigest()
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected) or actual != expected:
            raise ValueError(f"trusted policy integrity check failed for {repo_path}")
        contents[repo_path] = content

    # The bootstrap helper itself is loaded from BASE_SHA by the workflow. Check
    # that the running bytes are exactly the helper inventoried by that commit.
    # Git may check out LF blobs with CRLF on Windows; normalize that harmless
    # representation difference before comparing the trusted Git blob hash.
    running_helper = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(running_helper).hexdigest() != manifest["files"]["scripts/devsecops/prepare_trusted_policy.py"]:
        raise ValueError("trusted policy integrity check failed for running bootstrap helper")

    output.mkdir(parents=True, exist_ok=True)
    for repo_path, content in contents.items():
        target = output / Path(repo_path).name
        target.write_bytes(content)
        target.chmod(0o400)
    (output / "trusted-policy.sha256.json").write_bytes(manifest_bytes)
    (output / "trusted-policy.sha256.json").chmod(0o400)
    (output / "source-commit.txt").write_text(verified_sha + "\n", encoding="ascii")
    (output / "source-commit.txt").chmod(0o400)


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: prepare_trusted_policy.py BASE_SHA OUTPUT_DIR", file=sys.stderr)
        return 2
    try:
        materialize_trusted_policy(sys.argv[1], Path(sys.argv[2]), Path.cwd())
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"FAIL CLOSED: could not load policy from protected base: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
