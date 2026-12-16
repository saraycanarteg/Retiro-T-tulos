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
    "scripts/devsecops/safe_paths.py",
    ".gitleaks.toml",
    "scripts/devsecops/semgrep-reviewed-findings.json",
    "scripts/devsecops/trivy-reviewed-findings.json",
)
INTEGRITY_MANIFEST = "scripts/devsecops/trusted-policy.sha256.json"
HELPER_PATH = "scripts/devsecops/prepare_trusted_policy.py"

# Only a full, lowercase hexadecimal object name (SHA-1 or SHA-256 repositories)
# is accepted from the caller. Refs, revision expressions such as "HEAD~1" or
# "main:file", and anything beginning with "-" (which git would parse as an
# option) are rejected before any git process is started.
COMMIT_SHA_PATTERN = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
# Fixed internal revision used when the caller supplies no base (new branch push).
PARENT_REVISION = "HEAD^"


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values: dict[str, object] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"duplicate manifest key: {key}")
        values[key] = value
    return values


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def _prepare_output_dir(output_dir: Path, root: Path) -> Path:
    if output_dir.is_symlink():
        raise ValueError("trusted policy output directory must not be a symlink")
    output = output_dir.resolve()
    if output == root or root in output.parents:
        raise ValueError("trusted policy output must be outside the checked-out repository")
    if output.exists() and any(output.iterdir()):
        raise ValueError("trusted policy output directory must be empty")
    return output


def _requested_revision(base_sha: str) -> str:
    if not base_sha or set(base_sha) == {"0"}:
        return PARENT_REVISION
    if not COMMIT_SHA_PATTERN.fullmatch(base_sha):
        raise ValueError("BASE_SHA must be a full lowercase hexadecimal commit SHA")
    return base_sha


def resolve_base_commit(base_sha: str, root: Path) -> str:
    revision = _requested_revision(base_sha)
    verified_sha = _git(root, "rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip()
    if not COMMIT_SHA_PATTERN.fullmatch(verified_sha):
        raise ValueError("git did not resolve BASE_SHA to a full commit SHA")
    return verified_sha


def _load_manifest(manifest_bytes: bytes) -> dict[str, object]:
    try:
        # UnicodeDecodeError and JSONDecodeError are both ValueError subclasses.
        manifest = json.loads(manifest_bytes, object_pairs_hook=_reject_duplicate_keys)
    except ValueError as exc:
        raise ValueError("trusted policy integrity manifest is invalid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != {"files"} or not isinstance(manifest["files"], dict):
        raise ValueError("trusted policy integrity manifest has invalid structure")
    files = manifest["files"]
    if set(files) != set(TRUSTED_FILES):
        raise ValueError("trusted policy integrity manifest does not cover the exact trusted file set")
    return files


def _matches_expected_hash(content: bytes, expected: object) -> bool:
    return (
        isinstance(expected, str)
        and SHA256_PATTERN.fullmatch(expected) is not None
        and hashlib.sha256(content).hexdigest() == expected
    )


def _read_verified_files(root: Path, verified_sha: str, expected_hashes: dict[str, object]) -> dict[str, bytes]:
    contents: dict[str, bytes] = {}
    for repo_path in TRUSTED_FILES:
        content = _git(root, "show", f"{verified_sha}:{repo_path}")
        if not _matches_expected_hash(content, expected_hashes[repo_path]):
            raise ValueError(f"trusted policy integrity check failed for {repo_path}")
        contents[repo_path] = content
    return contents


def _verify_running_helper(expected_hashes: dict[str, object]) -> None:
    # The bootstrap helper itself is loaded from BASE_SHA by the workflow. Check
    # that the running bytes are exactly the helper inventoried by that commit.
    # Git may check out LF blobs with CRLF on Windows; normalize that harmless
    # representation difference before comparing the trusted Git blob hash.
    running_helper = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    if not _matches_expected_hash(running_helper, expected_hashes[HELPER_PATH]):
        raise ValueError("trusted policy integrity check failed for running bootstrap helper")


def _write_read_only(target: Path, content: bytes) -> None:
    target.write_bytes(content)
    target.chmod(0o400)


def _write_bundle(output: Path, contents: dict[str, bytes], manifest_bytes: bytes, verified_sha: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    for repo_path, content in contents.items():
        _write_read_only(output / Path(repo_path).name, content)
    _write_read_only(output / "trusted-policy.sha256.json", manifest_bytes)
    _write_read_only(output / "source-commit.txt", (verified_sha + "\n").encode("ascii"))


def materialize_trusted_policy(base_sha: str, output_dir: Path, repository_root: Path) -> None:
    root = repository_root.resolve()
    output = _prepare_output_dir(output_dir, root)
    verified_sha = resolve_base_commit(base_sha, root)
    manifest_bytes = _git(root, "show", f"{verified_sha}:{INTEGRITY_MANIFEST}")
    expected_hashes = _load_manifest(manifest_bytes)
    contents = _read_verified_files(root, verified_sha, expected_hashes)
    _verify_running_helper(expected_hashes)
    _write_bundle(output, contents, manifest_bytes, verified_sha)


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
