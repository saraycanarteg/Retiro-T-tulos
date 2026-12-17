"""Laboratorio PKI sintético (CA de pruebas, OCSP RFC 6960 y CRL RFC 5280).

Genera claves efímeras etiquetadas explícitamente como SOLO PRUEBAS; nunca usar
con certificados reales ni commitear claves privadas en el repositorio.
"""
from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.x509 import ocsp
from cryptography.x509.oid import NameOID

from .profiles import (
    AllowedDigest,
    AllowedSigAlg,
    CryptoProfile,
    RevocationPolicy,
    SignatureSchemePolicy,
    TrustAnchor,
)
from .verifier import canonical_signing_payload, cert_fingerprint_sha256

_HASH_MAP = {
    "SHA-256": (hashes.SHA256, hashlib.sha256),
    "SHA-384": (hashes.SHA384, hashlib.sha384),
    "SHA-512": (hashes.SHA512, hashlib.sha512),
}


def _generate_key(algorithm: str, rsa_bits: int = 3072) -> Any:
    if algorithm == "ECDSA-P256":
        return ec.generate_private_key(ec.SECP256R1())
    if algorithm == "ECDSA-P384":
        return ec.generate_private_key(ec.SECP384R1())
    if algorithm == "RSA-PSS":
        return rsa.generate_private_key(public_exponent=65537, key_size=rsa_bits)
    if algorithm == "Ed25519":
        return ed25519.Ed25519PrivateKey.generate()
    raise ValueError(f"Algoritmo no soportado en PKI lab: {algorithm}")


def _cert_sign_hash(private_key: Any) -> hashes.HashAlgorithm | None:
    if isinstance(private_key, ed25519.Ed25519PrivateKey):
        return None
    if isinstance(private_key, ec.EllipticCurvePrivateKey) and isinstance(
        private_key.curve, ec.SECP384R1
    ):
        return hashes.SHA384()
    return hashes.SHA256()


@dataclass
class TestCA:
    __test__ = False
    ca_id: str
    role_scope: Literal["UREG", "SENESCYT_MINEDEC"]
    algorithm: str
    private_key: Any
    certificate: x509.Certificate

    @classmethod
    def create(
        cls,
        ca_id: str,
        role_scope: Literal["UREG", "SENESCYT_MINEDEC"],
        *,
        algorithm: str = "ECDSA-P256",
        rsa_bits: int = 3072,
        now: datetime | None = None,
    ) -> "TestCA":
        current = now or datetime.now(timezone.utc)
        key = _generate_key(algorithm, rsa_bits=rsa_bits)
        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, "EC"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ESPE LAB - SOLO PRUEBAS"),
                x509.NameAttribute(NameOID.COMMON_NAME, f"Test Root CA {ca_id}"),
            ]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(current - timedelta(hours=1))
            .not_valid_after(current + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(private_key=key, algorithm=_cert_sign_hash(key))
        )
        return cls(
            ca_id=ca_id,
            role_scope=role_scope,
            algorithm=algorithm,
            private_key=key,
            certificate=cert,
        )

    @property
    def fingerprint_sha256(self) -> str:
        return cert_fingerprint_sha256(self.certificate)

    @property
    def cert_pem(self) -> str:
        return self.certificate.public_bytes(serialization.Encoding.PEM).decode("utf-8")

    def trust_anchor(self) -> TrustAnchor:
        return TrustAnchor(
            ca_id=self.ca_id,
            role_scope=self.role_scope,
            fingerprint_sha256=self.fingerprint_sha256,
            is_test_ca=True,
            cert_pem=self.cert_pem,
        )

    def issue_signer(
        self,
        common_name: str,
        *,
        algorithm: str | None = None,
        rsa_bits: int = 3072,
        valid_days: int = 365,
        expired: bool = False,
        digital_signature: bool = True,
        crl_distribution_url: str | None = None,
        now: datetime | None = None,
    ) -> tuple[Any, x509.Certificate]:
        current = now or datetime.now(timezone.utc)
        alg = algorithm or self.algorithm
        key = _generate_key(alg, rsa_bits=rsa_bits)
        not_before = current - timedelta(days=30 if expired else 0, hours=1)
        not_after = current - timedelta(hours=1) if expired else current + timedelta(days=valid_days)
        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, "EC"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ESPE LAB - SOLO PRUEBAS"),
                x509.NameAttribute(NameOID.COMMON_NAME, common_name),
            ]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(self.certificate.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(not_before)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=digital_signature,
                    content_commitment=True,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
        )
        if crl_distribution_url is not None:
            cert = cert.add_extension(
                x509.CRLDistributionPoints(
                    [
                        x509.DistributionPoint(
                            full_name=[x509.UniformResourceIdentifier(crl_distribution_url)],
                            relative_name=None,
                            reasons=None,
                            crl_issuer=None,
                        )
                    ]
                ),
                critical=False,
            )
        cert = cert.sign(
            private_key=self.private_key,
            algorithm=_cert_sign_hash(self.private_key),
        )
        return key, cert

    def build_ocsp_response(
        self,
        signer_cert: x509.Certificate,
        *,
        status: Literal["good", "revoked", "unknown"] = "good",
        this_update: datetime | None = None,
        next_update: datetime | None = None,
    ) -> bytes:
        current = this_update or datetime.now(timezone.utc)
        next_up = next_update or (current + timedelta(hours=1))
        ocsp_status = {
            "good": ocsp.OCSPCertStatus.GOOD,
            "revoked": ocsp.OCSPCertStatus.REVOKED,
            "unknown": ocsp.OCSPCertStatus.UNKNOWN,
        }[status]
        revocation_time = current - timedelta(minutes=5) if status == "revoked" else None
        revocation_reason = (
            x509.ReasonFlags.key_compromise if status == "revoked" else None
        )
        builder = ocsp.OCSPResponseBuilder().add_response(
            cert=signer_cert,
            issuer=self.certificate,
            algorithm=hashes.SHA256(),
            cert_status=ocsp_status,
            this_update=current,
            next_update=next_up,
            revocation_time=revocation_time,
            revocation_reason=revocation_reason,
        ).responder_id(ocsp.OCSPResponderEncoding.HASH, self.certificate)
        resp = builder.sign(self.private_key, _cert_sign_hash(self.private_key))
        return resp.public_bytes(serialization.Encoding.DER)

    def build_crl(
        self,
        revoked_serials: tuple[int, ...] = (),
        *,
        last_update: datetime | None = None,
        next_update: datetime | None = None,
    ) -> bytes:
        current = last_update or datetime.now(timezone.utc)
        next_up = next_update or (current + timedelta(hours=12))
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(self.certificate.subject)
            .last_update(current)
            .next_update(next_up)
        )
        for serial in revoked_serials:
            revoked = (
                x509.RevokedCertificateBuilder()
                .serial_number(serial)
                .revocation_date(current - timedelta(minutes=5))
                .build()
            )
            builder = builder.add_revoked_certificate(revoked)
        crl = builder.sign(self.private_key, _cert_sign_hash(self.private_key))
        return crl.public_bytes(serialization.Encoding.DER)


def sign_document(
    *,
    case_id: str,
    kind: str,
    content_bytes: bytes,
    profile_id: str,
    signer_key: Any,
    signer_cert: x509.Certificate,
    ca_cert: x509.Certificate,
    digest_alg: AllowedDigest = "SHA-256",
    signature_alg: AllowedSigAlg = "ECDSA-P256",
    ocsp_response_der: bytes | None = None,
    crl_der: bytes | None = None,
    ocsp_url: str | None = None,
) -> dict[str, Any]:
    hash_cls, py_hash = _HASH_MAP[digest_alg]
    doc_digest = py_hash(content_bytes).hexdigest()
    payload = canonical_signing_payload(case_id, kind, digest_alg, doc_digest, profile_id)

    if isinstance(signer_key, ec.EllipticCurvePrivateKey):
        sig = signer_key.sign(payload, ec.ECDSA(hash_cls()))
    elif isinstance(signer_key, rsa.RSAPrivateKey):
        sig = signer_key.sign(
            payload,
            padding.PSS(mgf=padding.MGF1(hash_cls()), salt_length=padding.PSS.MAX_LENGTH),
            hash_cls(),
        )
    elif isinstance(signer_key, ed25519.Ed25519PrivateKey):
        sig = signer_key.sign(payload)
    else:
        raise ValueError("Clave firmante no soportada")

    return {
        "profile_id": profile_id,
        "digest_alg": digest_alg,
        "signature_alg": signature_alg,
        "signature_b64": base64.b64encode(sig).decode("ascii"),
        "signer_cert_pem": signer_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8"),
        "issuer_cert_pem": ca_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8"),
        "ocsp_response_b64": (
            base64.b64encode(ocsp_response_der).decode("ascii") if ocsp_response_der else None
        ),
        "crl_b64": base64.b64encode(crl_der).decode("ascii") if crl_der else None,
        "ocsp_url": ocsp_url,
    }


def build_profile_for_cas(
    profile_id: str,
    version: str,
    cas: list[TestCA],
    *,
    allowed_digests: list[AllowedDigest] | None = None,
    allowed_signature_schemes: list[SignatureSchemePolicy] | None = None,
    revocation_policy: RevocationPolicy | None = None,
    status: Literal["draft", "active", "deprecated", "revoked"] = "draft",
) -> CryptoProfile:
    return CryptoProfile(
        profile_id=profile_id,
        version=version,
        status=status,
        allowed_digests=allowed_digests or ["SHA-256", "SHA-384"],
        allowed_signature_schemes=allowed_signature_schemes
        or [SignatureSchemePolicy(algorithm="ECDSA-P256", min_key_bits=256)],
        trust_anchors=[ca.trust_anchor() for ca in cas],
        revocation_policy=revocation_policy or RevocationPolicy(),
    )
