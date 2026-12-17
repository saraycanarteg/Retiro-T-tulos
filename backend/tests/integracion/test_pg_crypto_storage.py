"""Integración PostgreSQL + verificación PKI/OCSP/CRL + agilidad criptográfica + almacenamiento."""
import base64

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.modules.cripto import verifier
from app.modules.almacenamiento.storage import LocalFileStorage
from app.modules.auditoria.service import verify_audit_chain
from app.modules.cripto.pki_lab import TestCA, build_profile_for_cas, sign_document
from app.modules.cripto.profiles import SignatureSchemePolicy
from app.modules.identidad.passwords import hash_password

PASSWORD = "Clave-segura-demo-2026"
PDF_V1 = b"%PDF-1.4\n1 0 obj\n<< /Title (Resolucion V1) >>\nendobj\n%%EOF\n"
PDF_V2 = b"%PDF-1.4\n1 0 obj\n<< /Title (Resolucion V2) >>\nendobj\n%%EOF\n"


def _seed_user(engine, usuario: str, rol: str) -> str:
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios "
                "(usuario, nombre_visible, password_hash, activo) "
                "VALUES (:u, :u, :h, true) RETURNING id"
            ),
            {"u": usuario, "h": hash_password(PASSWORD)},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                "VALUES (:u, :r)"
            ),
            {"u": uid, "r": rol},
        )
        return str(uid)


def _login(client: TestClient, usuario: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"usuario": usuario, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _advance_to_legalizacion(client, est_h, dir_h, dir_id, uar_h, career="Ingeniería en Sistemas") -> str:
    # Asignar el director registra la carrera en el catálogo antes de solicitar.
    assert (
        client.put(
            f"/careers/{career}/director",
            json={"director_id": dir_id},
            headers=uar_h,
        ).status_code
        == 200
    )
    created = client.post("/cases", json={"career": career}, headers=est_h)
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    assert (
        client.post(
            f"/cases/{cid}/review/curricular",
            json={"approved": True, "reason": ""},
            headers=dir_h,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/cases/{cid}/review/uar",
            json={"approved": True, "reason": ""},
            headers=uar_h,
        ).status_code
        == 200
    )
    return cid


def test_pki_verification_fail_closed_storage_and_crypto_agility_rotation(
    db_engine, app_dsn, tmp_path, monkeypatch
):
    storage = LocalFileStorage(tmp_path / "objetos")
    app = create_app(app_dsn, storage=storage, require_pki=True)
    try:
        with TestClient(app) as client:
            _seed_user(db_engine, "pki_est", "estudiante")
            dir_id = _seed_user(db_engine, "pki_dir", "director")
            _seed_user(db_engine, "pki_uar1", "uar")
            _seed_user(db_engine, "pki_uar2", "uar")
            _seed_user(db_engine, "pki_sen", "senescyt")

            est = _login(client, "pki_est")
            director = _login(client, "pki_dir")
            uar1 = _login(client, "pki_uar1")
            uar2 = _login(client, "pki_uar2")
            sen = _login(client, "pki_sen")

            # 1. Perfil v1 (ECDSA-P256): registro + aprobación dual obligatoria.
            ca_v1 = TestCA.create("ca-minedec-v1", "SENESCYT_MINEDEC", algorithm="ECDSA-P256")
            prof_v1 = build_profile_for_cas(
                "espe-lab-v1",
                "1.0.0",
                [ca_v1],
                allowed_digests=["SHA-256"],
                allowed_signature_schemes=[
                    SignatureSchemePolicy(algorithm="ECDSA-P256", min_key_bits=256)
                ],
            )
            assert (
                client.post(
                    "/crypto-profiles", json=prof_v1.model_dump(mode="json"), headers=uar1
                ).status_code
                == 201
            )
            # Mismo actor no puede auto-aprobarse.
            assert (
                client.post("/crypto-profiles/espe-lab-v1/activate", headers=uar1).status_code
                == 409
            )
            assert (
                client.post("/crypto-profiles/espe-lab-v1/activate", headers=uar2).status_code
                == 200
            )

            # 2. Expediente #1 listo para recibir resolución firmada.
            c1 = _advance_to_legalizacion(client, est, director, dir_id, uar1)

            # Sin firma con require_pki=True -> 422
            assert (
                client.post(
                    f"/cases/{c1}/documents",
                    json={"kind": "resolucion", "content": "sin firma", "expected_hash": "a" * 64},
                    headers=sen,
                ).status_code
                == 422
            )

            key_v1, cert_v1 = ca_v1.issue_signer("Firmante SENESCYT V1", algorithm="ECDSA-P256")

            # 3. OCSP UNKNOWN -> fail-closed (PENDIENTE_REVOCACION), bloquea confirm.
            pdf_pending = PDF_V1 + b"%pending"
            bundle_unk = sign_document(
                case_id=c1,
                kind="resolucion",
                content_bytes=pdf_pending,
                profile_id="espe-lab-v1",
                signer_key=key_v1,
                signer_cert=cert_v1,
                ca_cert=ca_v1.certificate,
                ocsp_response_der=ca_v1.build_ocsp_response(cert_v1, status="unknown"),
            )
            r_unk = client.post(
                f"/cases/{c1}/documents",
                json={
                    "kind": "resolucion",
                    "content_base64": base64.b64encode(pdf_pending).decode("ascii"),
                    "file_name": "resolucion-pendiente.pdf",
                    "media_type": "application/pdf",
                    "signature_bundle": bundle_unk,
                },
                headers=sen,
            )
            assert r_unk.status_code == 201, r_unk.text
            assert r_unk.json()["verification"]["status"] == "PENDIENTE_REVOCACION"
            assert r_unk.json()["state"] == "EN_LEGALIZACION"
            assert client.post(f"/cases/{c1}/confirm", headers=uar1).status_code == 409

            # 4. OCSP REVOKED -> 422 (FALLIDA) y auditado.
            bundle_rev = sign_document(
                case_id=c1,
                kind="resolucion",
                content_bytes=PDF_V1,
                profile_id="espe-lab-v1",
                signer_key=key_v1,
                signer_cert=cert_v1,
                ca_cert=ca_v1.certificate,
                ocsp_response_der=ca_v1.build_ocsp_response(cert_v1, status="revoked"),
            )
            assert (
                client.post(
                    f"/cases/{c1}/documents",
                    json={
                        "kind": "resolucion",
                        "content_base64": base64.b64encode(PDF_V1).decode("ascii"),
                        "file_name": "resolucion-revocada.pdf",
                        "media_type": "application/pdf",
                        "signature_bundle": bundle_rev,
                    },
                    headers=sen,
                ).status_code
                == 422
            )

            # 5. OCSP GOOD -> VALIDA, almacena PDF real, permite descarga UAR y confirm.
            bundle_ok = sign_document(
                case_id=c1,
                kind="resolucion",
                content_bytes=PDF_V1,
                profile_id="espe-lab-v1",
                signer_key=key_v1,
                signer_cert=cert_v1,
                ca_cert=ca_v1.certificate,
                ocsp_response_der=ca_v1.build_ocsp_response(cert_v1, status="good"),
            )
            r_ok = client.post(
                f"/cases/{c1}/documents",
                json={
                    "kind": "resolucion",
                    "content_base64": base64.b64encode(PDF_V1).decode("ascii"),
                    "file_name": "resolucion-v1.pdf",
                    "media_type": "application/pdf",
                    "signature_bundle": bundle_ok,
                },
                headers=sen,
            )
            assert r_ok.status_code == 201, r_ok.text
            d1 = r_ok.json()["document"]["id"]
            assert r_ok.json()["document"]["has_cryptographic_signature"] is True
            assert r_ok.json()["state"] == "PENDIENTE_CONFIRMACION_DEMO"
            assert r_ok.json()["verification"]["status"] == "VALIDA"
            documents = client.get(f"/cases/{c1}", headers=uar1).json()["documents"]
            signed = next(document for document in documents if document["id"] == d1)
            assert signed["has_cryptographic_signature"] is True
            assert "signature_bundle" not in signed

            # Descarga protegida por RBAC e integridad SHA-256.
            assert client.get(f"/cases/{c1}/documents/{d1}/download", headers=sen).status_code == 403
            assert client.get(f"/cases/{c1}/documents/{d1}/download", headers=est).status_code == 403
            dl = client.get(f"/cases/{c1}/documents/{d1}/download", headers=uar1)
            assert dl.status_code == 200
            assert dl.content == PDF_V1

            assert client.post(f"/cases/{c1}/confirm", headers=uar1).json()["state"] == "LISTO_PARA_RETIRO"

            # 6. Agilidad criptográfica: rotar v1 (ECDSA) -> v2 (RSA-PSS-3072 + SHA-384).
            ca_v2 = TestCA.create("ca-minedec-v2", "SENESCYT_MINEDEC", algorithm="RSA-PSS")
            prof_v2 = build_profile_for_cas(
                "espe-lab-v2",
                "2.0.0",
                [ca_v2],
                allowed_digests=["SHA-384"],
                allowed_signature_schemes=[
                    SignatureSchemePolicy(algorithm="RSA-PSS", min_key_bits=3072)
                ],
            )
            assert (
                client.post(
                    "/crypto-profiles", json=prof_v2.model_dump(mode="json"), headers=uar1
                ).status_code
                == 201
            )
            assert (
                client.post("/crypto-profiles/espe-lab-v2/activate", headers=uar2).status_code
                == 200
            )

            # 7. Anti-downgrade en nuevo expediente #2: v1 (deprecated) rechazado, v2 aceptado.
            c2 = _advance_to_legalizacion(
                client, est, director, dir_id, uar1, career="Ingeniería Civil"
            )
            old_bundle = sign_document(
                case_id=c2,
                kind="resolucion",
                content_bytes=PDF_V2,
                profile_id="espe-lab-v1",
                signer_key=key_v1,
                signer_cert=cert_v1,
                ca_cert=ca_v1.certificate,
                ocsp_response_der=ca_v1.build_ocsp_response(cert_v1, status="good"),
            )
            assert (
                client.post(
                    f"/cases/{c2}/documents",
                    json={
                        "kind": "resolucion",
                        "content_base64": base64.b64encode(PDF_V2).decode("ascii"),
                        "file_name": "downgrade.pdf",
                        "media_type": "application/pdf",
                        "signature_bundle": old_bundle,
                    },
                    headers=sen,
                ).status_code
                == 422
            )

            key_v2, cert_v2 = ca_v2.issue_signer("Firmante SENESCYT V2", algorithm="RSA-PSS")
            v2_bundle = sign_document(
                case_id=c2,
                kind="resolucion",
                content_bytes=PDF_V2,
                profile_id="espe-lab-v2",
                signer_key=key_v2,
                signer_cert=cert_v2,
                ca_cert=ca_v2.certificate,
                digest_alg="SHA-384",
                signature_alg="RSA-PSS",
                crl_der=ca_v2.build_crl(),
            )
            r_v2 = client.post(
                f"/cases/{c2}/documents",
                json={
                    "kind": "resolucion",
                    "content_base64": base64.b64encode(PDF_V2).decode("ascii"),
                    "file_name": "resolucion-v2.pdf",
                    "media_type": "application/pdf",
                    "signature_bundle": v2_bundle,
                },
                headers=sen,
            )
            assert r_v2.status_code == 201, r_v2.text
            assert r_v2.json()["verification"]["status"] == "VALIDA"

            # 8. Lectura histórica dual: el documento #1 (v1 deprecated) sigue verificando VALIDA.
            hist = client.get(f"/cases/{c1}/documents/{d1}/verify", headers=uar1)
            assert hist.status_code == 200, hist.text
            assert hist.json()["profile_status"] == "deprecated"
            assert hist.json()["historical_read"] is True
            assert hist.json()["verification"]["status"] == "VALIDA"

            # 9. Re-verificar una resolución pendiente consulta OCSP actualizado y promueve el caso.
            c3 = _advance_to_legalizacion(
                client, est, director, dir_id, uar1, career="Medicina"
            )
            pending_pdf = PDF_V2 + b"%ocsp-pending"
            pending_bundle = sign_document(
                case_id=c3,
                kind="resolucion",
                content_bytes=pending_pdf,
                profile_id="espe-lab-v2",
                signer_key=key_v2,
                signer_cert=cert_v2,
                ca_cert=ca_v2.certificate,
                digest_alg="SHA-384",
                signature_alg="RSA-PSS",
                ocsp_response_der=ca_v2.build_ocsp_response(cert_v2, status="unknown"),
                ocsp_url="https://ocsp.invalid/",
            )
            pending_upload = client.post(
                f"/cases/{c3}/documents",
                json={
                    "kind": "resolucion",
                    "content_base64": base64.b64encode(pending_pdf).decode("ascii"),
                    "file_name": "resolucion-pendiente.pdf",
                    "media_type": "application/pdf",
                    "signature_bundle": pending_bundle,
                },
                headers=sen,
            )
            assert pending_upload.status_code == 201, pending_upload.text
            pending_id = pending_upload.json()["document"]["id"]
            assert pending_upload.json()["verification"]["status"] == "PENDIENTE_REVOCACION"
            monkeypatch.setattr(
                verifier,
                "_fetch_ocsp_der",
                lambda _url, _signer, _issuer: ca_v2.build_ocsp_response(
                    cert_v2, status="good"
                ),
            )
            reverified = client.post(
                f"/cases/{c3}/documents/{pending_id}/reverify",
                headers=uar1,
            )
            assert reverified.status_code == 200, reverified.text
            assert reverified.json()["verification"]["status"] == "VALIDA"
            assert reverified.json()["promoted_case"] is True
            assert reverified.json()["state"] == "PENDIENTE_CONFIRMACION_DEMO"
            stored_case = client.get(f"/cases/{c3}", headers=uar1).json()
            stored_pending = next(
                document for document in stored_case["documents"]
                if document["id"] == pending_id
            )
            assert stored_pending["verification_status"] == "VALIDA"

            # 10. La cadena de auditoría permanece íntegra.
            with app.state.backend.Session() as session:
                chain = verify_audit_chain(session)
                assert chain.valid, chain
    finally:
        app.state.backend.close()
