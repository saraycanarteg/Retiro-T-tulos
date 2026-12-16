"""Modelos de perfiles criptográficos versionados (CR-08, R-30)."""
from __future__ import annotations

import hashlib
import re
from typing import Literal

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from pydantic import BaseModel, Field, field_validator, model_validator

PROFILE_ID_RE = re.compile(r"^[a-z0-9-]+$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

ALWAYS_FORBIDDEN = frozenset(
    {
        "MD5",
        "SHA-1",
        "SHA1",
        "RSA-1024",
        "RSA-PKCS1V15-SHA1",
        "TLS-1.0",
        "TLS-1.1",
    }
)
MIN_BITS_BY_ALG: dict[str, int] = {
    "ECDSA-P256": 256,
    "ECDSA-P384": 384,
    "RSA-PSS": 3072,
    "Ed25519": 256,
}

AllowedDigest = Literal["SHA-256", "SHA-384", "SHA-512"]
AllowedSigAlg = Literal["ECDSA-P256", "ECDSA-P384", "RSA-PSS", "Ed25519"]
ProfileStatus = Literal["draft", "active", "deprecated", "revoked"]


class SignatureSchemePolicy(BaseModel):
    algorithm: AllowedSigAlg
    min_key_bits: int = Field(ge=256)
    pades_level: Literal["PAdES-B-B", "PAdES-B-T", "PAdES-B-LT", "PAdES-B-LTA"] = "PAdES-B-LT"

    @model_validator(mode="after")
    def validar_longitud_minima(self) -> "SignatureSchemePolicy":
        required = MIN_BITS_BY_ALG[self.algorithm]
        if self.min_key_bits < required:
            raise ValueError(
                f"{self.algorithm} requiere al menos {required} bits (recibido {self.min_key_bits})"
            )
        return self


class TrustAnchor(BaseModel):
    ca_id: str = Field(min_length=3, max_length=120)
    role_scope: Literal["UREG", "SENESCYT_MINEDEC"]
    fingerprint_sha256: str
    is_test_ca: bool = True
    cert_pem: str | None = None

    @field_validator("fingerprint_sha256")
    @classmethod
    def fingerprint_hex(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not HEX64_RE.match(cleaned):
            raise ValueError("fingerprint_sha256 debe tener 64 caracteres hexadecimales")
        return cleaned

    @model_validator(mode="after")
    def validar_pem_contra_huella(self) -> "TrustAnchor":
        if self.cert_pem:
            cert = x509.load_pem_x509_certificate(self.cert_pem.encode("utf-8"))
            actual = hashlib.sha256(
                cert.public_bytes(serialization.Encoding.DER)
            ).hexdigest()
            if actual != self.fingerprint_sha256:
                raise ValueError("La huella SHA-256 no coincide con cert_pem")
        return self


class RevocationPolicy(BaseModel):
    mode: Literal["fail-closed"] = "fail-closed"
    check_ocsp: bool = True
    check_crl: bool = True
    ocsp_max_age_seconds: int = Field(default=3600, ge=60, le=86400)
    crl_max_age_seconds: int = Field(default=86400, ge=300, le=604800)

    @model_validator(mode="after")
    def al_menos_un_mecanismo(self) -> "RevocationPolicy":
        if not self.check_ocsp and not self.check_crl:
            raise ValueError("La política fail-closed debe habilitar OCSP o CRL")
        return self


class CryptoProfile(BaseModel):
    profile_id: str = Field(min_length=3, max_length=80)
    version: str = Field(min_length=5, max_length=32)
    status: ProfileStatus = "draft"
    allow_historical_read: bool = True
    allowed_digests: list[AllowedDigest] = Field(min_length=1)
    allowed_signature_schemes: list[SignatureSchemePolicy] = Field(min_length=1)
    trust_anchors: list[TrustAnchor] = Field(min_length=1)
    revocation_policy: RevocationPolicy = Field(default_factory=RevocationPolicy)
    forbidden_algorithms: list[str] = Field(
        default_factory=lambda: [
            "MD5",
            "SHA-1",
            "RSA-1024",
            "RSA-PKCS1v15-SHA1",
            "TLS-1.0",
            "TLS-1.1",
        ],
        min_length=1,
    )

    @field_validator("profile_id")
    @classmethod
    def validar_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not PROFILE_ID_RE.match(cleaned):
            raise ValueError("profile_id solo admite a-z, 0-9 y guiones")
        return cleaned

    @field_validator("version")
    @classmethod
    def validar_version(cls, value: str) -> str:
        cleaned = value.strip()
        if not SEMVER_RE.match(cleaned):
            raise ValueError("version debe seguir formato semver X.Y.Z")
        return cleaned

    @model_validator(mode="after")
    def rechazar_algoritmos_obsoletos(self) -> "CryptoProfile":
        forbidden = {alg.strip().upper() for alg in self.forbidden_algorithms} | ALWAYS_FORBIDDEN
        for digest in self.allowed_digests:
            if digest.upper() in forbidden:
                raise ValueError(f"Digest prohibido/obsoleto: {digest}")
        for scheme in self.allowed_signature_schemes:
            if scheme.algorithm.upper() in forbidden:
                raise ValueError(f"Esquema de firma prohibido/obsoleto: {scheme.algorithm}")
        return self

    def scheme_for(self, algorithm: str) -> SignatureSchemePolicy | None:
        for scheme in self.allowed_signature_schemes:
            if scheme.algorithm == algorithm:
                return scheme
        return None

    def anchor_for(self, fingerprint_sha256: str, role_scope: str) -> TrustAnchor | None:
        target = fingerprint_sha256.lower()
        for anchor in self.trust_anchors:
            if anchor.role_scope == role_scope and anchor.fingerprint_sha256 == target:
                return anchor
        return None
