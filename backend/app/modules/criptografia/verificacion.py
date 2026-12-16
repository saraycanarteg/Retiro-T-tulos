"""Contrato explícito de verificación criptográfica.

Este módulo separa integridad, firma y confianza.  Los perfiles PAdES de
prueba son simulados y nunca deben interpretarse como certificados oficiales.
"""

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal, Mapping


VerificationStatus = Literal[
    "VALIDA",
    "FALLIDA",
    "PENDIENTE",
    "PENDIENTE_REVOCACION",
]


@dataclass(frozen=True)
class CryptoProfile:
    name: str
    algorithm: str
    requires_signature: bool
    allowed_issuers: tuple[str, ...] = ()


PROFILES: Mapping[str, CryptoProfile] = {
    "sha256-v1": CryptoProfile(
        name="sha256-v1",
        algorithm="SHA-256",
        requires_signature=False,
    ),
    "demo-pades-v1": CryptoProfile(
        name="demo-pades-v1",
        algorithm="SHA-256+PAdES-DEMO",
        requires_signature=True,
        allowed_issuers=("SENESCYT_TEST",),
    ),
}
ALLOWED_PROFILES = tuple(PROFILES)


@dataclass(frozen=True)
class VerificationResult:
    status: VerificationStatus
    sha256: str
    profile: str
    reason: str

    @property
    def valid(self) -> bool:
        return self.status == "VALIDA"

    def to_dict(self) -> dict[str, str]:
        return {
            "status": self.status,
            "sha256": self.sha256,
            "profile": self.profile,
            "reason": self.reason,
        }


def compute_sha256(content: bytes) -> str:
    return sha256(content).hexdigest()


def validate_profile(profile: str) -> CryptoProfile:
    try:
        return PROFILES[profile]
    except KeyError as exc:
        raise ValueError(f"Perfil criptográfico desconocido o no permitido: {profile}") from exc


def verify_hash(content: bytes, expected_hash: str) -> VerificationResult:
    """V1: compara el hash calculado con una referencia exacta."""
    digest = compute_sha256(content)
    if len(expected_hash) != 64:
        return VerificationResult(
            "FALLIDA", digest, "sha256-v1", "Hash esperado inválido"
        )
    if digest != expected_hash.lower():
        return VerificationResult(
            "FALLIDA", digest, "sha256-v1", "El archivo fue alterado"
        )
    return VerificationResult(
        "VALIDA", digest, "sha256-v1", "Integridad verificada"
    )


def verify_document(
    content: bytes,
    expected_hash: str,
    *,
    profile: str = "demo-pades-v1",
    signature_status: str = "PENDIENTE",
    issuer: str = "UNKNOWN",
    certificate_status: str = "PENDIENTE",
) -> VerificationResult:
    """Verifica integridad y, según el perfil, firma, emisor y certificado."""
    crypto_profile = validate_profile(profile)
    integrity = verify_hash(content, expected_hash)
    if not integrity.valid:
        return VerificationResult(
            "FALLIDA",
            integrity.sha256,
            profile,
            integrity.reason,
        )
    if not crypto_profile.requires_signature:
        return integrity

    issuer = issuer.strip().upper()
    if signature_status == "FALLIDA":
        return VerificationResult(
            "FALLIDA", integrity.sha256, profile, "Firma alterada o inválida"
        )
    if issuer not in crypto_profile.allowed_issuers:
        return VerificationResult(
            "PENDIENTE",
            integrity.sha256,
            profile,
            "Emisor desconocido; confianza institucional pendiente",
        )
    if certificate_status in ("FALLIDA", "REVOCADO", "EXPIRADO"):
        return VerificationResult(
            "FALLIDA",
            integrity.sha256,
            profile,
            f"Certificado {certificate_status.lower()}",
        )
    if certificate_status == "PENDIENTE_REVOCACION" or signature_status == "PENDIENTE_REVOCACION":
        return VerificationResult(
            "PENDIENTE_REVOCACION",
            integrity.sha256,
            profile,
            "Estado de revocación desconocido",
        )
    if signature_status != "VALIDA" or certificate_status != "VALIDA":
        return VerificationResult(
            "PENDIENTE",
            integrity.sha256,
            profile,
            "Firma o certificado pendiente de validación",
        )
    return VerificationResult(
        "VALIDA",
        integrity.sha256,
        profile,
        "Integridad y firma de prueba verificadas",
    )
