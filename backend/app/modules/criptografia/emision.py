"""Política de emisión para resoluciones del prototipo."""

from .verificacion import VerificationResult, compute_sha256, validate_profile, verify_document


def verify_resolution(content: bytes, expected_hash: str, *, profile: str,
                      signature_status: str, issuer: str,
                      certificate_status: str) -> VerificationResult:
    """Una comprobación de integridad sola no habilita la emisión."""
    if not validate_profile(profile).requires_signature:
        return VerificationResult(
            "FALLIDA", compute_sha256(content), profile,
            "La resolución requiere un perfil con firma",
        )
    return verify_document(
        content, expected_hash, profile=profile, signature_status=signature_status,
        issuer=issuer, certificate_status=certificate_status,
    )
