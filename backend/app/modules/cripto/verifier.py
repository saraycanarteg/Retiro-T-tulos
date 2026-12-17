"""Verificador criptográfico pluggable con X.509, OCSP/CRL fail-closed y agilidad."""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.x509 import ocsp
from pydantic import BaseModel, Field

from .profiles import ALWAYS_FORBIDDEN, CryptoProfile

VerificationStatus = Literal["VALIDA", "FALLIDA", "PENDIENTE_REVOCACION"]

_HASH_ALGS: dict[str, tuple[type[hashes.HashAlgorithm], Any]] = {
    "SHA-256": (hashes.SHA256, hashlib.sha256),
    "SHA-384": (hashes.SHA384, hashlib.sha384),
    "SHA-512": (hashes.SHA512, hashlib.sha512),
}


class SignatureBundle(BaseModel):
    profile_id: str = Field(min_length=3, max_length=80)
    digest_alg: str = Field(min_length=3, max_length=32)
    signature_alg: str = Field(min_length=3, max_length=32)
    signature_b64: str = Field(min_length=16, max_length=8192)
    signer_cert_pem: str = Field(min_length=64, max_length=16384)
    issuer_cert_pem: str = Field(min_length=64, max_length=16384)
    ocsp_response_b64: str | None = Field(default=None, max_length=32768)
    crl_b64: str | None = Field(default=None, max_length=131072)
    ocsp_url: str | None = Field(default=None, max_length=512)


@dataclass(frozen=True)
class VerificationResult:
    status: VerificationStatus
    profile_id: str
    digest_alg: str
    signature_alg: str
    sha256: str
    document_digest: str
    signer_fingerprint: str
    ca_id: str | None
    revocation_status: str
    reason: str
    verified_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "profile_id": self.profile_id,
            "digest_alg": self.digest_alg,
            "signature_alg": self.signature_alg,
            "sha256": self.sha256,
            "document_digest": self.document_digest,
            "signer_fingerprint": self.signer_fingerprint,
            "ca_id": self.ca_id,
            "revocation_status": self.revocation_status,
            "reason": self.reason,
            "verified_at": self.verified_at,
        }


def cert_fingerprint_sha256(cert: x509.Certificate) -> str:
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def canonical_signing_payload(
    case_id: str,
    kind: str,
    digest_alg: str,
    document_digest: str,
    profile_id: str,
) -> bytes:
    """Vincula la firma al expediente, tipo, digest y perfil para evitar replay."""
    body = {
        "case_id": str(case_id),
        "digest_alg": digest_alg,
        "document_digest": document_digest.lower(),
        "kind": kind,
        "profile_id": profile_id,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _verify_raw_signature(
    public_key: Any,
    signature: bytes,
    data: bytes,
    signature_alg: str | None,
    hash_alg: hashes.HashAlgorithm | None,
) -> None:
    if isinstance(public_key, ec.EllipticCurvePublicKey):
        if hash_alg is None:
            raise InvalidSignature("ECDSA requiere algoritmo de hash")
        public_key.verify(signature, data, ec.ECDSA(hash_alg))
        return
    if isinstance(public_key, rsa.RSAPublicKey):
        if hash_alg is None:
            raise InvalidSignature("RSA requiere algoritmo de hash")
        if signature_alg == "RSA-PSS":
            public_key.verify(
                signature,
                data,
                padding.PSS(mgf=padding.MGF1(hash_alg), salt_length=padding.PSS.MAX_LENGTH),
                hash_alg,
            )
            return
        public_key.verify(signature, data, padding.PKCS1v15(), hash_alg)
        return
    if isinstance(public_key, ed25519.Ed25519PublicKey):
        public_key.verify(signature, data)
        return
    raise InvalidSignature("Tipo de clave pública no soportado")


def _verify_cert_signature(cert: x509.Certificate, issuer_cert: x509.Certificate) -> None:
    issuer_key = issuer_cert.public_key()
    sig_hash = cert.signature_hash_algorithm
    if isinstance(issuer_key, rsa.RSAPublicKey):
        try:
            issuer_key.verify(
                cert.signature,
                cert.tbs_certificate_bytes,
                padding.PKCS1v15(),
                sig_hash,
            )
            return
        except InvalidSignature:
            issuer_key.verify(
                cert.signature,
                cert.tbs_certificate_bytes,
                padding.PSS(mgf=padding.MGF1(sig_hash), salt_length=padding.PSS.AUTO),
                sig_hash,
            )
            return
    _verify_raw_signature(
        issuer_key, cert.signature, cert.tbs_certificate_bytes, None, sig_hash
    )


def _key_matches_scheme(public_key: Any, signature_alg: str, min_bits: int) -> tuple[bool, str]:
    if signature_alg == "ECDSA-P256":
        ok = isinstance(public_key, ec.EllipticCurvePublicKey) and isinstance(
            public_key.curve, ec.SECP256R1
        )
        return ok, "La clave del firmante no es ECDSA-P256"
    if signature_alg == "ECDSA-P384":
        ok = isinstance(public_key, ec.EllipticCurvePublicKey) and isinstance(
            public_key.curve, ec.SECP384R1
        )
        return ok, "La clave del firmante no es ECDSA-P384"
    if signature_alg == "RSA-PSS":
        if not isinstance(public_key, rsa.RSAPublicKey):
            return False, "La clave del firmante no es RSA"
        if public_key.key_size < min_bits:
            return False, f"Clave RSA débil ({public_key.key_size} < {min_bits} bits)"
        return True, ""
    if signature_alg == "Ed25519":
        ok = isinstance(public_key, ed25519.Ed25519PublicKey)
        return ok, "La clave del firmante no es Ed25519"
    return False, f"Esquema no soportado: {signature_alg}"


def _fetch_ocsp_der(
    ocsp_url: str,
    signer_cert: x509.Certificate,
    issuer_cert: x509.Certificate,
) -> bytes | None:
    req = (
        ocsp.OCSPRequestBuilder()
        .add_certificate(signer_cert, issuer_cert, hashes.SHA256())
        .build()
    )
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.post(
                ocsp_url,
                content=req.public_bytes(serialization.Encoding.DER),
                headers={"Content-Type": "application/ocsp-request"},
            )
        if resp.status_code != 200:
            return None
        return resp.content
    except Exception:
        return None


def _crl_distribution_urls(signer_cert: x509.Certificate) -> tuple[str, ...]:
    try:
        points = signer_cert.extensions.get_extension_for_class(
            x509.CRLDistributionPoints
        ).value
    except x509.ExtensionNotFound:
        return ()
    urls: list[str] = []
    for point in points:
        if point.full_name is None:
            continue
        for name in point.full_name:
            if not isinstance(name, x509.UniformResourceIdentifier):
                continue
            parsed = urlsplit(name.value)
            if parsed.scheme in ("http", "https") and parsed.hostname:
                urls.append(name.value)
    return tuple(dict.fromkeys(urls))


def _fetch_crl_der(crl_url: str) -> bytes | None:
    try:
        with httpx.Client(timeout=3.0, follow_redirects=False) as client:
            resp = client.get(crl_url)
        if resp.status_code != 200 or len(resp.content) > 1_000_000:
            return None
        return resp.content
    except Exception:
        return None


def _check_ocsp(
    ocsp_der: bytes,
    signer_cert: x509.Certificate,
    issuer_cert: x509.Certificate,
    now: datetime,
    max_age_seconds: int,
) -> tuple[str, str]:
    try:
        resp = ocsp.load_der_ocsp_response(ocsp_der)
    except Exception:
        return "UNKNOWN", "Respuesta OCSP malformada"
    if resp.response_status != ocsp.OCSPResponseStatus.SUCCESSFUL:
        return "UNKNOWN", f"Respuesta OCSP no exitosa ({resp.response_status.name})"
    try:
        _verify_raw_signature(
            issuer_cert.public_key(),
            resp.signature,
            resp.tbs_response_bytes,
            None,
            resp.signature_hash_algorithm,
        )
    except Exception:
        return "UNKNOWN", "Firma OCSP inválida"
    if resp.serial_number != signer_cert.serial_number:
        return "UNKNOWN", "Respuesta OCSP corresponde a otro certificado"
    this_update = resp.this_update_utc
    if this_update is None or (now - this_update).total_seconds() > max_age_seconds:
        return "STALE", "Respuesta OCSP vencida o fuera de ventana de frescura"
    if resp.next_update_utc is not None and now > resp.next_update_utc:
        return "STALE", "Respuesta OCSP expirada (next_update)"
    if resp.certificate_status == ocsp.OCSPCertStatus.REVOKED:
        return "REVOKED", "Certificado revocado según OCSP"
    if resp.certificate_status == ocsp.OCSPCertStatus.GOOD:
        return "GOOD", "OCSP válido (GOOD)"
    return "UNKNOWN", "Estado OCSP UNKNOWN (fail-closed)"


def _check_crl(
    crl_der: bytes,
    signer_cert: x509.Certificate,
    issuer_cert: x509.Certificate,
    now: datetime,
    max_age_seconds: int,
) -> tuple[str, str]:
    try:
        crl = x509.load_der_x509_crl(crl_der)
    except Exception:
        return "UNKNOWN", "CRL malformada"
    if crl.issuer != issuer_cert.subject:
        return "UNKNOWN", "CRL emitida por otra CA"
    if not crl.is_signature_valid(issuer_cert.public_key()):
        return "UNKNOWN", "Firma CRL inválida"
    last_update = crl.last_update_utc
    next_update = crl.next_update_utc
    if (now - last_update).total_seconds() > max_age_seconds:
        return "STALE", "CRL fuera de ventana de frescura"
    if next_update is not None and now > next_update:
        return "STALE", "CRL expirada (next_update)"
    if crl.get_revoked_certificate_by_serial_number(signer_cert.serial_number) is not None:
        return "REVOKED", "Certificado revocado según CRL"
    return "GOOD", "CRL válida (no revocado)"


def _fail(
    status: VerificationStatus,
    bundle: SignatureBundle,
    sha256_hex: str,
    doc_digest: str,
    signer_fp: str,
    ca_id: str | None,
    rev_status: str,
    reason: str,
    now: datetime,
) -> VerificationResult:
    return VerificationResult(
        status=status,
        profile_id=bundle.profile_id,
        digest_alg=bundle.digest_alg,
        signature_alg=bundle.signature_alg,
        sha256=sha256_hex,
        document_digest=doc_digest,
        signer_fingerprint=signer_fp,
        ca_id=ca_id,
        revocation_status=rev_status,
        reason=reason,
        verified_at=now.isoformat(),
    )


def verify_document_signature(
    *,
    case_id: str,
    kind: str,
    content_bytes: bytes,
    bundle: SignatureBundle,
    profile: CryptoProfile,
    expected_role_scope: Literal["UREG", "SENESCYT_MINEDEC"],
    is_historical: bool = False,
    refresh_revocation: bool = False,
    now: datetime | None = None,
) -> VerificationResult:
    current = now or datetime.now(timezone.utc)
    sha256_hex = hashlib.sha256(content_bytes).hexdigest()

    # 1. Validar estado del perfil (anti-downgrade en cargas nuevas; lectura dual en históricas).
    if bundle.profile_id != profile.profile_id:
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            "profile_id del paquete no coincide con el perfil evaluado", current,
        )
    if profile.status == "revoked":
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"El perfil {profile.profile_id} está revocado", current,
        )
    if not is_historical and profile.status != "active":
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"Anti-downgrade: el perfil {profile.profile_id} no está activo ({profile.status})",
            current,
        )
    if is_historical and profile.status == "deprecated" and not profile.allow_historical_read:
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"El perfil histórico {profile.profile_id} no permite lectura histórica",
            current,
        )
    if profile.status == "draft":
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"El perfil {profile.profile_id} está en borrador", current,
        )

    # 2. Validar algoritmos contra el perfil y la lista de prohibidos.
    forbidden = {a.upper() for a in profile.forbidden_algorithms} | ALWAYS_FORBIDDEN
    if bundle.digest_alg.upper() in forbidden or bundle.digest_alg not in profile.allowed_digests:
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"Digest {bundle.digest_alg} no permitido por el perfil {profile.profile_id}",
            current,
        )
    scheme = profile.scheme_for(bundle.signature_alg)
    if bundle.signature_alg.upper() in forbidden or scheme is None:
        return _fail(
            "FALLIDA", bundle, sha256_hex, "", "", None, "NOT_CHECKED",
            f"Esquema de firma {bundle.signature_alg} no permitido por el perfil {profile.profile_id}",
            current,
        )

    hash_cls, py_hash = _HASH_ALGS[bundle.digest_alg]
    doc_digest = py_hash(content_bytes).hexdigest()

    # 3. Cargar certificados y verificar ancla de confianza (CA).
    try:
        signer_cert = x509.load_pem_x509_certificate(bundle.signer_cert_pem.encode("utf-8"))
        issuer_cert = x509.load_pem_x509_certificate(bundle.issuer_cert_pem.encode("utf-8"))
    except Exception:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, "", None, "NOT_CHECKED",
            "Certificados X.509 PEM inválidos", current,
        )

    signer_fp = cert_fingerprint_sha256(signer_cert)
    issuer_fp = cert_fingerprint_sha256(issuer_cert)
    anchor = profile.anchor_for(issuer_fp, expected_role_scope)
    if anchor is None:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, None, "NOT_CHECKED",
            f"CA no confiable para el ámbito {expected_role_scope}", current,
        )

    # 4. Validar cadena X.509, vigencia, BasicConstraints, KeyUsage y longitud de clave.
    try:
        ca_bc = issuer_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if not ca_bc.ca:
            raise ValueError("El certificado emisor no tiene BasicConstraints CA=True")
        _verify_cert_signature(issuer_cert, issuer_cert)
        if signer_cert.issuer != issuer_cert.subject:
            raise ValueError("El emisor del certificado firmante no coincide con la CA")
        _verify_cert_signature(signer_cert, issuer_cert)
    except Exception as exc:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            f"Cadena de certificación inválida: {exc}", current,
        )

    try:
        signer_bc = signer_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if signer_bc.ca:
            return _fail(
                "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
                "El certificado firmante no puede ser una CA", current,
            )
    except x509.ExtensionNotFound:
        pass

    try:
        ku = signer_cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not ku.digital_signature:
            return _fail(
                "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
                "El certificado firmante carece de KeyUsage digital_signature", current,
            )
    except x509.ExtensionNotFound:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            "El certificado firmante carece de extensión KeyUsage", current,
        )

    if current < issuer_cert.not_valid_before_utc or current > issuer_cert.not_valid_after_utc:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            "Certificado de CA fuera de vigencia", current,
        )
    if current < signer_cert.not_valid_before_utc or current > signer_cert.not_valid_after_utc:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            "Certificado firmante vencido o aún no vigente", current,
        )

    key_ok, key_err = _key_matches_scheme(
        signer_cert.public_key(), bundle.signature_alg, scheme.min_key_bits
    )
    if not key_ok:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            key_err, current,
        )

    # 5. Verificar firma digital sobre el payload canónico vinculado al expediente.
    try:
        signature = base64.b64decode(bundle.signature_b64, validate=True)
        payload = canonical_signing_payload(
            case_id, kind, bundle.digest_alg, doc_digest, bundle.profile_id
        )
        _verify_raw_signature(
            signer_cert.public_key(),
            signature,
            payload,
            bundle.signature_alg,
            hash_cls(),
        )
    except Exception:
        return _fail(
            "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id, "NOT_CHECKED",
            "Firma digital inválida o documento/expediente alterado", current,
        )

    # 6. Verificar revocación en modo estricto fail-closed (R-29).
    policy = profile.revocation_policy
    revocation_confirmed = False
    revocation_notes: list[str] = []

    if policy.check_ocsp:
        ocsp_der: bytes | None = None
        if bundle.ocsp_response_b64 and not (refresh_revocation and bundle.ocsp_url):
            try:
                ocsp_der = base64.b64decode(bundle.ocsp_response_b64, validate=True)
            except Exception:
                revocation_notes.append("OCSP base64 inválido")
        elif bundle.ocsp_url:
            ocsp_der = _fetch_ocsp_der(bundle.ocsp_url, signer_cert, issuer_cert)
            if ocsp_der is None:
                revocation_notes.append("Responder OCSP no disponible")

        if ocsp_der is not None:
            ocsp_status, ocsp_msg = _check_ocsp(
                ocsp_der, signer_cert, issuer_cert, current, policy.ocsp_max_age_seconds
            )
            revocation_notes.append(ocsp_msg)
            if ocsp_status == "REVOKED":
                return _fail(
                    "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id,
                    "REVOKED", ocsp_msg, current,
                )
            if ocsp_status == "GOOD":
                revocation_confirmed = True

    if not revocation_confirmed and policy.check_crl:
        crl_der: bytes | None = None
        distribution_urls = _crl_distribution_urls(signer_cert) if refresh_revocation else ()
        if distribution_urls:
            for crl_url in distribution_urls[:4]:
                crl_der = _fetch_crl_der(crl_url)
                if crl_der is not None:
                    break
            if crl_der is None:
                revocation_notes.append("No se pudo obtener una CRL actualizada")
        elif bundle.crl_b64:
            try:
                crl_der = base64.b64decode(bundle.crl_b64, validate=True)
            except Exception:
                revocation_notes.append("CRL base64 inválida")
        if crl_der is not None:
            crl_status, crl_msg = _check_crl(
                crl_der, signer_cert, issuer_cert, current, policy.crl_max_age_seconds
            )
            revocation_notes.append(crl_msg)
            if crl_status == "REVOKED":
                return _fail(
                    "FALLIDA", bundle, sha256_hex, doc_digest, signer_fp, anchor.ca_id,
                    "REVOKED", crl_msg, current,
                )
            if crl_status == "GOOD":
                revocation_confirmed = True

    if not revocation_confirmed:
        reason = "; ".join(revocation_notes) if revocation_notes else "Sin evidencia vigente de OCSP/CRL"
        return _fail(
            "PENDIENTE_REVOCACION",
            bundle,
            sha256_hex,
            doc_digest,
            signer_fp,
            anchor.ca_id,
            "UNKNOWN",
            f"Verificación fail-closed: {reason}",
            current,
        )

    return VerificationResult(
        status="VALIDA",
        profile_id=bundle.profile_id,
        digest_alg=bundle.digest_alg,
        signature_alg=bundle.signature_alg,
        sha256=sha256_hex,
        document_digest=doc_digest,
        signer_fingerprint=signer_fp,
        ca_id=anchor.ca_id,
        revocation_status="GOOD",
        reason="; ".join(revocation_notes),
        verified_at=current.isoformat(),
    )
