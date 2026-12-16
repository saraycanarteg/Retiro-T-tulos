"""Trust bundle tests: base commit is authoritative, PR working tree is not."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from prepare_trusted_policy import (
    INTEGRITY_MANIFEST,
    TRUSTED_FILES,
    main,
    materialize_trusted_policy,
    resolve_base_commit,
)


SOURCE_ROOT = Path(__file__).resolve().parents[2]


class TrustedPolicyTests(unittest.TestCase):
    def git(self, root: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    def trusted_bytes(self, repo_path: str) -> bytes:
        if repo_path in {
            "scripts/devsecops/prepare_trusted_policy.py",
            "scripts/devsecops/evaluate_semgrep.py",
            "scripts/devsecops/evaluate_trivy.py",
            "scripts/devsecops/safe_paths.py",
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
            base = self.git(root, "rev-parse", "HEAD")
            with self.assertRaises(subprocess.CalledProcessError):
                materialize_trusted_policy(base, Path(temporary) / "out", root)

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

    # --- shared safe_paths module is part of the trust bundle --------------

    def test_hash_mismatch_in_shared_safe_paths_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root, alter_hash="scripts/devsecops/safe_paths.py")
            output = Path(temporary) / "out"
            with self.assertRaisesRegex(ValueError, "integrity check failed for scripts/devsecops/safe_paths.py"):
                materialize_trusted_policy(base, output, root)

    def test_materialized_evaluators_import_only_the_bundled_safe_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, trusted = self.create_trusted_commit(root)
            bundle = Path(temporary) / "trusted-policy"
            materialize_trusted_policy(base, bundle, root)
            self.assertEqual((bundle / "safe_paths.py").read_bytes(), trusted["scripts/devsecops/safe_paths.py"])
            # A PR-controlled module in the working directory must never shadow the bundled helper.
            (root / "safe_paths.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
            report = Path(temporary) / "semgrep.json"
            report.write_text('{"results": []}', encoding="utf-8")
            baseline = Path(temporary) / "semgrep-baseline.json"
            baseline.write_text('{"findings": []}', encoding="utf-8")
            for flags in ([], ["-I"]):
                with self.subTest(flags=flags):
                    completed = subprocess.run(
                        [sys.executable, *flags, str(bundle / "evaluate_semgrep.py"), str(report), str(baseline)],
                        cwd=root, capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(completed.returncode, 0, completed.stderr)

    # --- command argument injection through BASE_SHA ----------------------

    MALICIOUS_BASE_SHAS = (
        "--output=/tmp/pwned",
        "-c",
        "--upload-pack=touch /tmp/pwned",
        "--exec-path=/tmp",
        "-" + "a" * 40,
        "HEAD",
        "HEAD~1",
        "main",
        "refs/heads/main",
        "a" * 39,
        "a" * 41,
        "A" * 40,
        "a" * 40 + "\n",
        "a" * 40 + " --all",
        "a" * 40 + ":.gitleaks.toml",
        "g" * 40,
    )

    def test_malicious_base_sha_is_rejected_before_running_git(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            output = Path(temporary) / "out"
            for candidate in self.MALICIOUS_BASE_SHAS:
                with self.subTest(candidate=candidate), \
                        patch("prepare_trusted_policy.subprocess.run") as run:
                    with self.assertRaisesRegex(ValueError, "full lowercase hexadecimal commit SHA"):
                        materialize_trusted_policy(candidate, output, root)
                    run.assert_not_called()
                    self.assertFalse(output.exists())

    def test_resolve_base_commit_rejects_option_like_value(self) -> None:
        root = Path.cwd()
        with patch("prepare_trusted_policy.subprocess.run") as run:
            with self.assertRaises(ValueError):
                resolve_base_commit("--version", root)
            run.assert_not_called()

    def test_main_fails_closed_for_malicious_base_sha(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, \
                patch("sys.argv", ["prepare_trusted_policy.py", "--output=/tmp/pwned", str(Path(temporary) / "out")]), \
                patch("prepare_trusted_policy.subprocess.run") as run, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(), 2)
            run.assert_not_called()
        self.assertIn("FAIL CLOSED", errors.getvalue())

    def test_main_rejects_wrong_argument_count(self) -> None:
        with patch("sys.argv", ["prepare_trusted_policy.py", "a" * 40]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 2)

    def test_full_sha_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root)
            self.assertRegex(base, r"^[0-9a-f]{40}$")
            self.assertEqual(resolve_base_commit(base, root), base)

    def test_empty_or_zero_base_sha_uses_parent_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, trusted = self.create_trusted_commit(root)
            (root / "unrelated.txt").write_text("next commit\n", encoding="utf-8")
            self.git(root, "add", "unrelated.txt")
            self.git(root, "commit", "-qm", "next commit")
            for candidate in ("", "0" * 40):
                with self.subTest(candidate=candidate):
                    output = Path(temporary) / f"out-{len(candidate)}"
                    materialize_trusted_policy(candidate, output, root)
                    self.assertEqual((output / "source-commit.txt").read_text().strip(), base)
                    self.assertEqual((output / ".gitleaks.toml").read_bytes(), trusted[".gitleaks.toml"])

    def test_non_utf8_manifest_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            self.create_trusted_commit(root)
            (root / INTEGRITY_MANIFEST).write_bytes(b"\xff\xfe{")
            self.git(root, "add", INTEGRITY_MANIFEST)
            self.git(root, "commit", "-qm", "binary manifest")
            invalid_base = self.git(root, "rev-parse", "HEAD")
            with self.assertRaisesRegex(ValueError, "manifest is invalid JSON"):
                materialize_trusted_policy(invalid_base, Path(temporary) / "out", root)

    def test_non_empty_output_directory_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            base, _ = self.create_trusted_commit(root)
            output = Path(temporary) / "out"
            output.mkdir()
            (output / "planted.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must be empty"):
                materialize_trusted_policy(base, output, root)


if __name__ == "__main__":
    unittest.main()
