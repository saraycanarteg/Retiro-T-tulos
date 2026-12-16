"""Path confinement shared by the trusted DevSecOps evaluators.

This module is part of the trusted policy bundle: it is materialized from the
protected base commit next to the evaluators and verified by SHA-256.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

JSON_SUFFIX = ".json"


class ValidationError(ValueError):
    """Input cannot be safely evaluated under the repository policy."""


def allowed_roots(repository_root: Path) -> tuple[str, ...]:
    """Directories from which report, baseline and output files may be used."""
    roots = [str(repository_root), tempfile.gettempdir()]
    runner_temp = os.environ.get("RUNNER_TEMP")
    if runner_temp:
        roots.append(runner_temp)
    return tuple(os.path.normcase(os.path.realpath(root)) for root in roots)


def confine_path(candidate: str, roots: tuple[str, ...], suffix: str | None = None) -> str:
    """Return the canonical path if, after resolving symlinks and '..', it stays inside a root."""
    resolved = os.path.normcase(os.path.realpath(candidate))
    for root in roots:
        if resolved.startswith(root.rstrip(os.sep) + os.sep):
            if suffix and not resolved.endswith(suffix):
                raise ValidationError(f"expected a {suffix} file: {candidate}")
            return resolved
    raise ValidationError(f"path is outside the allowed directories: {candidate}")


def confine_json(candidate: Path, roots: tuple[str, ...]) -> str:
    """Confine a command-line JSON file argument to the allowed directories."""
    return confine_path(str(candidate), roots, JSON_SUFFIX)


def confine_to_repository(repository_root: Path, relative: str) -> str:
    """Resolve a report-supplied path against the repository; reject anything that escapes it."""
    root = os.path.normcase(os.path.realpath(repository_root))
    return confine_path(os.path.join(root, relative), (root,))
