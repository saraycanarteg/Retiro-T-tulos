"""Tests policy loading from the protected base commit rather than the PR working tree."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from prepare_trusted_policy import POLICY_FILES, materialize_trusted_policy


class TrustedPolicyTests(unittest.TestCase):
    def git(self, root: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    def test_working_tree_policy_edits_do_not_change_materialized_base_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            self.git(root, "init", "-q")
            self.git(root, "config", "user.name", "Test")
            self.git(root, "config", "user.email", "test@example.invalid")
            for repo_path in POLICY_FILES:
                target = root / repo_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(f"trusted:{repo_path}\n".encode("utf-8"))
            integrity = {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in POLICY_FILES}
            manifest = root / "scripts/devsecops/trusted-policy.sha256.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({"files": integrity}), encoding="utf-8")
            self.git(root, "add", ".")
            self.git(root, "commit", "-qm", "trusted policy")
            base = self.git(root, "rev-parse", "HEAD")
            for repo_path in POLICY_FILES:
                (root / repo_path).write_bytes(b"PR-controlled policy with extra allowlist\n")
            output = Path(temporary) / "trusted-policy"
            materialize_trusted_policy(base, output, root)
            for repo_path in POLICY_FILES:
                expected = f"trusted:{repo_path}\n"
                self.assertEqual((output / Path(repo_path).name).read_text(encoding="utf-8"), expected)

    def test_missing_base_policy_fails_instead_of_using_pr_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            self.git(root, "init", "-q")
            (root / ".gitleaks.toml").write_text("PR-controlled policy\n", encoding="utf-8")
            with self.assertRaises(subprocess.CalledProcessError):
                materialize_trusted_policy("HEAD", Path(temporary) / "trusted", root)

    def test_base_policy_hash_mismatch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            self.git(root, "init", "-q")
            self.git(root, "config", "user.name", "Test")
            self.git(root, "config", "user.email", "test@example.invalid")
            for repo_path in POLICY_FILES:
                target = root / repo_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(f"policy:{repo_path}\n".encode("utf-8"))
            hashes = {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in POLICY_FILES}
            hashes[POLICY_FILES[0]] = "0" * 64
            manifest = root / "scripts/devsecops/trusted-policy.sha256.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({"files": hashes}), encoding="utf-8")
            self.git(root, "add", ".")
            self.git(root, "commit", "-qm", "tampered policy manifest")
            base = self.git(root, "rev-parse", "HEAD")
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                materialize_trusted_policy(base, Path(temporary) / "trusted", root)


if __name__ == "__main__":
    unittest.main()
