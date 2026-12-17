"""Pruebas del verificador criptográfico X.509/OCSP/CRL y agilidad criptográfica."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.modules.cripto.pki_lab import TestCA, build_profile_for_cas, sign_document
from app.modules.cripto.profiles import CryptoProfile, SignatureSchemePolicy
from app.modules.cripto.verifier import SignatureBundle, verify_document_signature

SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def _make_active_setup(alg: str = "ECDSA-P256", digest: str = "SHA-256"):
    ca = TestCA.create(f"ca-minedec-{alg.lower()}", "SENESCYT_MINEDEC", algorithm=alg)
    min_bits = 3072 if alg == "RSA-PSS" else (384 if alg == "ECDSA-P384" else 256)
    profile = build_profile_for_cas(
        f"espe-lab-{alg.lower()}",
        "1.0.0",
        [ca],
        allowed_digests=[digest],
        allowed_signature_schemes=[SignatureSchemePolicy(algorithm=alg, min_key_bits=min_bits)],
        status="active",
    )
    key, cert = ca.issue_signer("Firmante MINEDEC Lab", algorithm=alg)
    return ca, profile, key, cert


@pytest.mark.parametrize(
    ("alg", "digest"),
    [
        ("ECDSA-P256", "SHA-256"),
        ("RSA-PSS", "SHA-384"),
        ("Ed25519", "SHA-512"),
    ],
)
def test_valid_signature_with_fresh_ocsp_across_algorithms(alg, digest):
    ca, profile, key, cert = _make_active_setup(alg, digest)
    ocsp_der = ca.build_ocsp_response(cert, status="good")
    bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            digest_alg=digest,
            signature_alg=alg,
            ocsp_response_der=ocsp_der,
        )
    )
    result = verify_document_signature(
        case_id="case-1",
        kind="resolucion",
        content_bytes=SAMPLE_PDF,
        bundle=bundle,
        profile=profile,
        expected_role_scope="SENESCYT_MINEDEC",
    )
    assert result.status == "VALIDA"
    assert result.revocation_status == "GOOD"
    assert result.ca_id == ca.ca_id


def test_tampered_content_and_cross_case_replay_fail():
    ca, profile, key, cert = _make_active_setup()
    ocsp_der = ca.build_ocsp_response(cert, status="good")
    bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-A",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ocsp_der,
        )
    )
    tampered = verify_document_signature(
        case_id="case-A",
        kind="resolucion",
        content_bytes=SAMPLE_PDF + b"alterado",
        bundle=bundle,
        profile=profile,
        expected_role_scope="SENESCYT_MINEDEC",
    )
    assert tampered.status == "FALLIDA"

    replayed = verify_document_signature(
        case_id="case-B",
        kind="resolucion",
        content_bytes=SAMPLE_PDF,
        bundle=bundle,
        profile=profile,
        expected_role_scope="SENESCYT_MINEDEC",
    )
    assert replayed.status == "FALLIDA"


def test_untrusted_ca_wrong_scope_expired_cert_and_weak_rsa_fail():
    ca, profile, key, cert = _make_active_setup()
    ocsp_der = ca.build_ocsp_response(cert, status="good")
    bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ocsp_der,
        )
    )
    wrong_scope = verify_document_signature(
        case_id="case-1",
        kind="certificado",
        content_bytes=SAMPLE_PDF,
        bundle=bundle,
        profile=profile,
        expected_role_scope="UREG",
    )
    assert wrong_scope.status == "FALLIDA"

    exp_key, exp_cert = ca.issue_signer("Firmante Expirado", expired=True)
    exp_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=exp_key,
            signer_cert=exp_cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ca.build_ocsp_response(exp_cert, status="good"),
        )
    )
    expired = verify_document_signature(
        case_id="case-1",
        kind="resolucion",
        content_bytes=SAMPLE_PDF,
        bundle=exp_bundle,
        profile=profile,
        expected_role_scope="SENESCYT_MINEDEC",
    )
    assert expired.status == "FALLIDA"
    assert "vencido" in expired.reason.lower()

    rsa_ca, rsa_profile, _, _ = _make_active_setup("RSA-PSS", "SHA-384")
    weak_key, weak_cert = rsa_ca.issue_signer("RSA 2048 Debil", algorithm="RSA-PSS", rsa_bits=2048)
    weak_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=rsa_profile.profile_id,
            signer_key=weak_key,
            signer_cert=weak_cert,
            ca_cert=rsa_ca.certificate,
            digest_alg="SHA-384",
            signature_alg="RSA-PSS",
            ocsp_response_der=rsa_ca.build_ocsp_response(weak_cert, status="good"),
        )
    )
    weak = verify_document_signature(
        case_id="case-1",
        kind="resolucion",
        content_bytes=SAMPLE_PDF,
        bundle=weak_bundle,
        profile=rsa_profile,
        expected_role_scope="SENESCYT_MINEDEC",
    )
    assert weak.status == "FALLIDA"
    assert "débil" in weak.reason.lower()


def test_revocation_ocsp_crl_and_fail_closed_unknown_or_stale():
    ca, profile, key, cert = _make_active_setup()

    # 1. OCSP REVOKED -> FALLIDA
    rev_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ca.build_ocsp_response(cert, status="revoked"),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=rev_bundle,
            profile=profile,
            expected_role_scope="SENESCYT_MINEDEC",
        ).status
        == "FALLIDA"
    )

    # 2. CRL revoked -> FALLIDA
    crl_rev_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            crl_der=ca.build_crl(revoked_serials=(cert.serial_number,)),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=crl_rev_bundle,
            profile=profile,
            expected_role_scope="SENESCYT_MINEDEC",
        ).status
        == "FALLIDA"
    )

    # 3. CRL limpia y fresca sin OCSP -> VALIDA
    crl_ok_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            crl_der=ca.build_crl(),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=crl_ok_bundle,
            profile=profile,
            expected_role_scope="SENESCYT_MINEDEC",
        ).status
        == "VALIDA"
    )

    # 4. OCSP UNKNOWN o vencido sin CRL -> PENDIENTE_REVOCACION (fail-closed)
    unk_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ca.build_ocsp_response(cert, status="unknown"),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=unk_bundle,
            profile=profile,
            expected_role_scope="SENESCYT_MINEDEC",
        ).status
        == "PENDIENTE_REVOCACION"
    )

    stale_time = datetime.now(timezone.utc) - timedelta(hours=4)
    stale_bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ca.build_ocsp_response(
                cert,
                status="good",
                this_update=stale_time,
                next_update=stale_time + timedelta(hours=1),
            ),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=stale_bundle,
            profile=profile,
            expected_role_scope="SENESCYT_MINEDEC",
        ).status
        == "PENDIENTE_REVOCACION"
    )


def test_historical_reverification_fetches_current_crl(monkeypatch):
    ca, profile, _, _ = _make_active_setup()
    key, cert = ca.issue_signer(
        "Firmante con punto CRL",
        algorithm="ECDSA-P256",
        crl_distribution_url="https://crl.example.test/issuer.crl",
    )
    stale = datetime.now(timezone.utc) - timedelta(days=2)
    bundle = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=profile.profile_id,
            signer_key=key,
            signer_cert=cert,
            ca_cert=ca.certificate,
            ocsp_response_der=ca.build_ocsp_response(cert, status="unknown"),
            crl_der=ca.build_crl(
                last_update=stale,
                next_update=stale + timedelta(hours=1),
            ),
        )
    )
    fetched_urls: list[str] = []
    monkeypatch.setattr(
        "app.modules.cripto.verifier._fetch_crl_der",
        lambda url: fetched_urls.append(url) or ca.build_crl(),
    )

    result = verify_document_signature(
        case_id="case-1",
        kind="resolucion",
        content_bytes=SAMPLE_PDF,
        bundle=bundle,
        profile=profile,
        expected_role_scope="SENESCYT_MINEDEC",
        is_historical=True,
        refresh_revocation=True,
    )

    assert fetched_urls == ["https://crl.example.test/issuer.crl"]
    assert result.status == "VALIDA"
    assert result.revocation_status == "GOOD"


def test_profile_rejects_obsolete_algorithms_and_enforces_anti_downgrade():
    ca = TestCA.create("ca-obsolete", "SENESCYT_MINEDEC")
    with pytest.raises(ValidationError):
        CryptoProfile(
            profile_id="espe-bad",
            version="1.0.0",
            allowed_digests=["SHA-1"],  # type: ignore[list-item]
            allowed_signature_schemes=[SignatureSchemePolicy(algorithm="ECDSA-P256", min_key_bits=256)],
            trust_anchors=[ca.trust_anchor()],
        )
    with pytest.raises(ValidationError):
        SignatureSchemePolicy(algorithm="RSA-PSS", min_key_bits=1024)

    ca2, prof2, key2, cert2 = _make_active_setup()
    dep2 = prof2.model_copy(update={"status": "deprecated"})
    rev2 = prof2.model_copy(update={"status": "revoked"})
    b2 = SignatureBundle.model_validate(
        sign_document(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            profile_id=prof2.profile_id,
            signer_key=key2,
            signer_cert=cert2,
            ca_cert=ca2.certificate,
            ocsp_response_der=ca2.build_ocsp_response(cert2, status="good"),
        )
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=b2,
            profile=dep2,
            expected_role_scope="SENESCYT_MINEDEC",
            is_historical=False,
        ).status
        == "FALLIDA"
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=b2,
            profile=dep2,
            expected_role_scope="SENESCYT_MINEDEC",
            is_historical=True,
        ).status
        == "VALIDA"
    )
    assert (
        verify_document_signature(
            case_id="case-1",
            kind="resolucion",
            content_bytes=SAMPLE_PDF,
            bundle=b2,
            profile=rev2,
            expected_role_scope="SENESCYT_MINEDEC",
            is_historical=True,
        ).status
        == "FALLIDA"
    )
