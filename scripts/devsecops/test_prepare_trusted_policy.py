"""Trust bundle tests: base commit is authoritative, PR working tree is not."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from prepare_trusted_policy import INTEGRITY_MANIFEST, TRUSTED_FILES, materialize_trusted_policy


SOURCE_ROOT = Path(__file__).resolve().parents[2]


class TrustedPolicyTests(unittest.TestCase):
    def git(self, root: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    def trusted_bytes(self, repo_path: str) -> bytes:
        if repo_path in {
            "scripts/devsecops/prepare_trusted_policy.py",
            "scripts/devsecops/evaluate_semgrep.py",
            "scripts/devsecops/evaluate_trivy.py",
        }:
            content = (SOURCE_ROOT / repo_path).read_bytes()
        else:
            content = f"trusted fixture for {repo_path}\n".encode("utf-8")
        return content.replace(b"\r\n", b"\n")

    def create_trusted_commit(self, root: Path, *, alter_hash: str | None = None) -> tuple[str, dict[str, bytes]]:
        root.mkdir(parents=True, exist_ok=True)
        self.git(root, "init", "-q")
        self.git(root, "config", "user.name", "Test")
        self.git(root, "config", "user.email", "test@example.invalid")
        files: dict[str, bytes] = {}
        for repo_path in TRUSTED_FILES:
            content = self.trusted_bytes(repo_path)
            target = root / repo_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            files[repo_path] = content
        hashes = {path: hashlib.sha256(content).hexdigest() for path, content in files.items()}
        if alter_hash:
            hashes[alter_hash] = "0" * 64
        manifest_path = root / INTEGRITY_MANIFEST
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps({"files": hashes}), encoding="utf-8")
        self.git(root, "add", ".")
        self.git(root, "commit", "-qm", "trusted policy bundle")
        return self.git(root, "rev-parse", "HEAD"), files

    def test_pr_tree_changes_to_scripts_and_policies_are_never_materialized(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, trusted = self.create_trusted_commit(root)
            for repo_path in TRUSTED_FILES:
                (root / repo_path).write_bytes(b"PR-controlled replacement\n")
            output = Path(temporary) / "trusted-policy"
            materialize_trusted_policy(base, output, root)
            for repo_path, expected in trusted.items():
                self.assertEqual((output / Path(repo_path).name).read_bytes(), expected)
            self.assertEqual((output / "source-commit.txt").read_text().strip(), base)

    def test_missing_base_helper_or_manifest_fails_closed_without_pr_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            self.git(root, "init", "-q")
            self.git(root, "config", "user.name", "Test")
            self.git(root, "config", "user.email", "test@example.invalid")
            target = root / ".gitleaks.toml"
            target.write_text("PR policy must not be used\n", encoding="utf-8")
            self.git(root, "add", ".")
            self.git(root, "commit", "-qm", "incomplete base")
            with self.assertRaises(subprocess.CalledProcessError):
                materialize_trusted_policy("HEAD", Path(temporary) / "out", root)

    def test_hash_mismatch_in_policy_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root, alter_hash=".gitleaks.toml")
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                materialize_trusted_policy(base, Path(temporary) / "out", root)

    def test_hash_mismatch_in_trusted_evaluator_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root, alter_hash="scripts/devsecops/evaluate_trivy.py")
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                materialize_trusted_policy(base, Path(temporary) / "out", root)

    def test_hash_mismatch_in_running_bootstrap_helper_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(
                root, alter_hash="scripts/devsecops/prepare_trusted_policy.py"
            )
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                materialize_trusted_policy(base, Path(temporary) / "out", root)

    def test_missing_base_evaluator_does_not_fallback_to_pr_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            self.create_trusted_commit(root)
            evaluator = "scripts/devsecops/evaluate_semgrep.py"
            self.git(root, "rm", evaluator)
            self.git(root, "commit", "-qm", "remove trusted evaluator")
            base = self.git(root, "rev-parse", "HEAD")
            (root / evaluator).parent.mkdir(parents=True, exist_ok=True)
            (root / evaluator).write_text("PR evaluator must not be used\n", encoding="utf-8")
            with self.assertRaises(subprocess.CalledProcessError):
                materialize_trusted_policy(base, Path(temporary) / "out", root)

    def test_manifest_must_cover_exact_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root)
            manifest = root / INTEGRITY_MANIFEST
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["files"].pop("scripts/devsecops/evaluate_semgrep.py")
            manifest.write_text(json.dumps(data), encoding="utf-8")
            self.git(root, "add", INTEGRITY_MANIFEST)
            self.git(root, "commit", "-qm", "invalid inventory")
            invalid_base = self.git(root, "rev-parse", "HEAD")
            with self.assertRaisesRegex(ValueError, "exact trusted file set"):
                materialize_trusted_policy(invalid_base, Path(temporary) / "out", root)
            self.assertNotEqual(base, invalid_base)

    def test_duplicate_manifest_keys_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root)
            manifest = root / INTEGRITY_MANIFEST
            manifest.write_text('{"files":{},"files":{}}', encoding="utf-8")
            self.git(root, "add", INTEGRITY_MANIFEST)
            self.git(root, "commit", "-qm", "duplicate manifest key")
            invalid_base = self.git(root, "rev-parse", "HEAD")
            with self.assertRaisesRegex(ValueError, "manifest is invalid JSON"):
                materialize_trusted_policy(invalid_base, Path(temporary) / "out", root)
            self.assertNotEqual(base, invalid_base)

    def test_output_must_be_outside_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root)
            with self.assertRaisesRegex(ValueError, "outside the checked-out repository"):
                materialize_trusted_policy(base, root / "trusted-out", root)


if __name__ == "__main__":
    unittest.main()
