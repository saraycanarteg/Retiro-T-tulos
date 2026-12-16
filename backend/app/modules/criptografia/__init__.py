"""Adaptador criptográfico versionado para el prototipo."""

from .verificacion import (
    ALLOWED_PROFILES,
    PROFILES,
    VerificationResult,
    compute_sha256,
    verify_document,
)

__all__ = [
    "ALLOWED_PROFILES",
    "PROFILES",
    "VerificationResult",
    "compute_sha256",
    "verify_document",
]
