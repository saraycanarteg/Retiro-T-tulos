from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import base64
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.main import app, store
from app.memory_backend import NATIONAL_HOLIDAYS
from app.modules.cripto.pki_lab import TestCA, build_profile_for_cas, sign_document
from app.modules.cripto.profiles import SignatureSchemePolicy


@pytest.fixture
def client():
    store.cases.clear()
    store.slots.clear()
    store.closures.clear()
    with TestClient(app) as c:
        yield c


def headers(role, user=None):
    return {"X-Demo-Role": role, "X-Demo-User": user or role}


def ready(client):
    student, director, uar, external = map(headers, ("estudiante", "director", "uar", "senescyt"))
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=student).json()["id"]
    url = "/cases/" + cid
    assert client.post(url + "/review/curricular", json={"approved": True}, headers=director).status_code == 200
    assert client.post(url + "/review/uar", json={"approved": True}, headers=uar).status_code == 200
    content = "resolucion ficticia"
    digest = sha256(content.encode()).hexdigest()
    response = client.post(url + "/documents", json={"kind": "resolucion", "content": content, "expected_hash": digest}, headers=external)
    assert response.status_code == 201
    assert response.json()["document"]["has_cryptographic_signature"] is False
    document = client.get(url, headers=uar).json()["documents"][0]
    assert document["has_cryptographic_signature"] is False
    assert client.post(url + "/confirm", headers=uar).status_code == 200
    return url


def test_health_and_permissions(client):
    assert client.get("/health").json()["status"] == "ok"
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=headers("estudiante", "a")).json()["id"]
    assert client.get("/cases/" + cid, headers=headers("estudiante", "b")).status_code == 404
    assert client.post("/cases/" + cid + "/documents", json={"kind": "acta", "content": "demo"}, headers=headers("director")).status_code == 403


def test_invalid_transition(client):
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=headers("estudiante")).json()["id"]
    assert client.post("/cases/" + cid + "/confirm", headers=headers("uar")).status_code == 409


def test_hash_and_external_access(client):
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=headers("estudiante")).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": True}, headers=headers("director"))
    client.post(url + "/review/uar", json={"approved": True}, headers=headers("uar"))
    assert client.post(url + "/documents", json={"kind": "resolucion", "content": "demo", "expected_hash": "0"*64}, headers=headers("senescyt")).status_code == 422
    assert client.get(url, headers=headers("senescyt")).status_code == 403


def test_booking_and_delivery(client):
    url = ready(client)
    local_day = datetime.now(ZoneInfo("America/Guayaquil")).date() + timedelta(days=1)
    while local_day.weekday() >= 5 or local_day in NATIONAL_HOLIDAYS:
        local_day += timedelta(days=1)
    future = datetime.combine(local_day, time(10, 0), ZoneInfo("America/Guayaquil")).isoformat()
    for slot in ("s1", "s2"):
        assert client.post("/slots", json={"id": slot, "site": "UAR", "starts_at": future}, headers=headers("uar")).status_code == 201
    assert client.post(url + "/appointment", json={"slot_id": "s1"}, headers=headers("estudiante")).status_code == 200
    assert client.post(url + "/appointment", json={"slot_id": "s2"}, headers=headers("uar")).status_code == 422
    assert client.post(url + "/appointment", json={"slot_id": "s2", "reason": "Cambio"}, headers=headers("uar")).status_code == 200
    booked = client.get(url, headers=headers("estudiante")).json()
    assert booked["appointment"] == booked["appointment_slot"]["id"] == "s2"
    assert client.post(url + "/deliver", json={"identity_checked": False}, headers=headers("uar")).status_code == 409
    assert client.post(url + "/deliver", json={"identity_checked": True}, headers=headers("uar")).status_code == 200
    assert client.post(url + "/deliver", json={"identity_checked": True}, headers=headers("uar")).status_code == 409


def test_schedule_rejects_out_of_hours_weekends_and_national_holidays(client):
    uar = headers("uar")
    cases = [
        ("too-early", datetime(2027, 1, 4, 6, 30, tzinfo=ZoneInfo("America/Guayaquil"))),
        ("too-late", datetime(2027, 1, 4, 15, 30, tzinfo=ZoneInfo("America/Guayaquil"))),
        ("weekend", datetime(2027, 1, 2, 10, 0, tzinfo=ZoneInfo("America/Guayaquil"))),
        ("holiday", datetime(2027, 1, 1, 10, 0, tzinfo=ZoneInfo("America/Guayaquil"))),
    ]
    for slot_id, starts_at in cases:
        response = client.post("/slots", json={
            "id": slot_id, "site": "UAR", "starts_at": starts_at.isoformat()
        }, headers=uar)
        assert response.status_code == 422


def test_local_closure_blocks_slot(client):
    uar = headers("uar")
    closed_day = date.today() + timedelta(days=1)
    while closed_day.weekday() >= 5 or closed_day in NATIONAL_HOLIDAYS:
        closed_day += timedelta(days=1)
    assert client.post("/calendar/closures", json={
        "day": closed_day.isoformat(), "site": "UAR", "reason": "Feriado local"
    }, headers=uar).status_code == 201
    starts_at = datetime.combine(closed_day, time(10, 0), ZoneInfo("America/Guayaquil"))
    response = client.post("/slots", json={
        "id": "closed", "site": "UAR", "starts_at": starts_at.isoformat()
    }, headers=uar)
    assert response.status_code == 422


def test_family_delivery_requires_uar_certificate_upload(client):
    url = ready(client)
    starts_at = datetime.now(ZoneInfo("America/Guayaquil")).replace(
        hour=10, minute=0, second=0, microsecond=0
    ) + timedelta(days=2)
    while starts_at.weekday() >= 5 or starts_at.date() in NATIONAL_HOLIDAYS:
        starts_at += timedelta(days=1)
    assert client.post("/slots", json={
        "id": "family", "site": "UAR", "starts_at": starts_at.isoformat()
    }, headers=headers("uar")).status_code == 201
    assert client.post(url + "/appointment", json={"slot_id": "family"},
                       headers=headers("estudiante")).status_code == 200
    delivery = client.post(url + "/deliver", json={
        "identity_checked": True, "recipient": "familiar"
    }, headers=headers("uar"))
    assert delivery.status_code == 200
    assert delivery.json()["state"] == "PENDIENTE_CONSTANCIA_ENTREGA"
    cert = {"content": "%PDF-1.4\nconstancia ficticia", "file_name": "constancia.pdf"}
    denied = client.post(url + "/delivery-certificate", json=cert, headers=headers("estudiante"))
    assert denied.status_code == 403
    uploaded = client.post(url + "/delivery-certificate", json=cert, headers=headers("uar"))
    assert uploaded.status_code == 201
    assert uploaded.json()["state"] == "ENTREGADO"


def test_list_cases_respects_role_scope(client):
    c1 = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=headers("estudiante", "est-a")).json()["id"]
    c2 = client.post("/cases", json={"career": "Ingeniería Civil"}, headers=headers("estudiante", "est-b")).json()["id"]

    est_a_list = client.get("/cases", headers=headers("estudiante", "est-a"))
    assert est_a_list.status_code == 200
    assert [c["id"] for c in est_a_list.json()] == [c1]

    uar_list = client.get("/cases", headers=headers("uar"))
    assert uar_list.status_code == 200
    assert {c["id"] for c in uar_list.json()} == {c1, c2}
    assert all("student_username" in c for c in uar_list.json())

    assert client.get("/cases", headers=headers("senescyt")).status_code == 403


def test_provisional_copy_and_audit_verify_in_memory(client):
    est = headers("estudiante")
    uar = headers("uar")
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=est).json()["id"]

    prov = client.get(f"/cases/{cid}/provisional-copy", headers=est)
    assert prov.status_code == 409
    assert client.get(f"/cases/{cid}/provisional-copy", headers=headers("estudiante", "otro")).status_code == 404
    assert client.get(f"/cases/{cid}/provisional-copy", headers=headers("senescyt")).status_code == 403

    assert client.post(f"/cases/{cid}/review/curricular", json={"approved": True}, headers=headers("director")).status_code == 200
    assert client.get(f"/cases/{cid}/provisional-copy", headers=est).status_code == 409
    assert client.post(f"/cases/{cid}/review/uar", json={"approved": True}, headers=uar).status_code == 200
    prov = client.get(f"/cases/{cid}/provisional-copy", headers=est)
    assert prov.status_code == 200
    assert prov.headers["content-type"] == "application/pdf"
    assert "no-store" in prov.headers.get("cache-control", "")
    assert prov.content.startswith(b"%PDF-1.4")
    assert b"COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACION" in prov.content
    startxref = int(prov.content.rsplit(b"startxref\n", 1)[1].splitlines()[0])
    assert prov.content[startxref:startxref + 4] == b"xref"

    payload = "resolucion oficial"
    assert client.post(
        f"/cases/{cid}/documents",
        json={"kind": "resolucion", "content": payload, "expected_hash": sha256(payload.encode()).hexdigest()},
        headers=headers("senescyt"),
    ).status_code == 201
    assert client.get(f"/cases/{cid}/provisional-copy", headers=est).status_code == 410

    assert client.get("/audit/verify", headers=est).status_code == 403
    assert client.get("/audit/verify", headers=uar).json()["valid"] is True


def test_reverify_pending_resolution_persists_and_promotes_case(client, monkeypatch):
    ca = TestCA.create("ca-reverify", "SENESCYT_MINEDEC", algorithm="ECDSA-P256")
    profile = build_profile_for_cas(
        f"reverify-{uuid4().hex}",
        "1.0.0",
        [ca],
        allowed_digests=["SHA-256"],
        allowed_signature_schemes=[
            SignatureSchemePolicy(algorithm="ECDSA-P256", min_key_bits=256)
        ],
    )
    creator = headers("uar", "uar-reverify-creator")
    approver = headers("uar", "uar-reverify-approver")
    assert client.post("/crypto-profiles", json=profile.model_dump(mode="json"), headers=creator).status_code == 201
    assert client.post(f"/crypto-profiles/{profile.profile_id}/activate", headers=approver).status_code == 200

    est = headers("estudiante", "est-reverify")
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=est).json()["id"]
    assert client.post(f"/cases/{cid}/review/curricular", json={"approved": True}, headers=headers("director")).status_code == 200
    assert client.post(f"/cases/{cid}/review/uar", json={"approved": True}, headers=approver).status_code == 200
    key, cert = ca.issue_signer("Firmante de prueba", algorithm="ECDSA-P256")
    content = b"%PDF-1.4\nresolucion pendiente\n%%EOF\n"
    bundle = sign_document(
        case_id=cid,
        kind="resolucion",
        content_bytes=content,
        profile_id=profile.profile_id,
        signer_key=key,
        signer_cert=cert,
        ca_cert=ca.certificate,
        ocsp_response_der=ca.build_ocsp_response(cert, status="unknown"),
        ocsp_url="https://ocsp.invalid/",
    )
    uploaded = client.post(
        f"/cases/{cid}/documents",
        json={
            "kind": "resolucion",
            "content_base64": base64.b64encode(content).decode("ascii"),
            "file_name": "resolucion.pdf",
            "media_type": "application/pdf",
            "signature_bundle": bundle,
        },
        headers=headers("senescyt"),
    )
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["document"]["id"]
    assert uploaded.json()["verification"]["status"] == "PENDIENTE_REVOCACION"

    from app.modules.cripto import verifier

    monkeypatch.setattr(
        verifier,
        "_fetch_ocsp_der",
        lambda _url, _signer, _issuer: ca.build_ocsp_response(cert, status="good"),
    )
    result = client.post(
        f"/cases/{cid}/documents/{document_id}/reverify",
        headers=approver,
    )
    assert result.status_code == 200, result.text
    assert result.json()["verification"]["status"] == "VALIDA"
    assert result.json()["promoted_case"] is True
    assert result.json()["state"] == "PENDIENTE_CONFIRMACION_DEMO"
    case = client.get(f"/cases/{cid}", headers=approver).json()
    assert case["documents"][0]["verification_status"] == "VALIDA"


def _next_working_day(start=None):
    day = start or datetime.now(ZoneInfo("America/Guayaquil")).date() + timedelta(days=1)
    while day.weekday() >= 5 or day in NATIONAL_HOLIDAYS:
        day += timedelta(days=1)
    return day


def test_catalog_ces_eligibility_and_duplicate_requests(client):
    uar, student = headers("uar"), headers("estudiante", "cat-a")
    closed = client.put("/careers/Carrera%20cerrada%20demo", json={"ces_estado": "no_vigente"}, headers=uar)
    assert closed.status_code == 200 and closed.json()["eligible"] is False
    assert client.put("/careers/X", json={"ces_estado": "vigente"}, headers=student).status_code == 403
    assert client.get("/careers", headers=headers("senescyt")).status_code == 403
    visible = {c["name"] for c in client.get("/careers", headers=student).json()}
    assert "Ingeniería en Sistemas" in visible and "Carrera cerrada demo" not in visible

    assert client.post("/cases", json={"career": "No existe"}, headers=student).status_code == 422
    assert client.post("/cases", json={"career": "Carrera cerrada demo"}, headers=student).status_code == 422
    assert client.post("/cases", json={"career": "Ingeniería Civil"}, headers=student).status_code == 201
    duplicate = client.post("/cases", json={"career": "Ingeniería Civil"}, headers=student)
    assert duplicate.status_code == 409 and "solicitud activa" in duplicate.json()["detail"]
    other = client.post("/cases", json={"career": "Ingeniería Civil"}, headers=headers("estudiante", "cat-b"))
    assert other.status_code == 201


def test_detained_stage_and_resubmit_note(client):
    student = headers("estudiante")
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=student).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": False, "reason": "Falta Control"}, headers=headers("director"))
    assert client.get(url, headers=student).json()["detained_stage"] == "curricular"
    assert client.get("/cases", headers=student).json()[0]["detained_stage"] == "curricular"
    resubmitted = client.post(url + "/resubmit", json={"note": "Ya aprobé Control"}, headers=student)
    assert resubmitted.status_code == 200 and resubmitted.json()["detained_stage"] is None
    history = client.get(url, headers=headers("uar")).json()["history"]
    assert history[-1]["action"] == "reingreso" and history[-1]["nota"] == "Ya aprobé Control"
    # El director recibe el reingreso con la nota y el motivo anterior; el estudiante no.
    pending = client.get(url, headers=headers("director")).json()["resubmission"]
    assert pending["stage"] == "curricular" and pending["note"] == "Ya aprobé Control"
    assert pending["previous_reason"] == "Falta Control" and pending["at"]
    assert "resubmission" not in client.get(url, headers=student).json()
    client.post(url + "/review/curricular", json={"approved": True}, headers=headers("director"))
    assert "resubmission" not in client.get(url, headers=headers("uar")).json()
    # Un reingreso que vuelve a la UAR no se muestra al director.
    client.post(url + "/review/uar", json={"approved": False, "reason": "Acta ilegible"}, headers=headers("uar"))
    client.post(url + "/resubmit", json={}, headers=student)
    assert client.get(url, headers=headers("uar")).json()["resubmission"]["stage"] == "uar"
    assert "resubmission" not in client.get(url, headers=headers("director")).json()


def test_cancel_appointment_and_no_show_rules(client):
    url = ready(client)
    starts_at = datetime.combine(_next_working_day(), time(10, 0), ZoneInfo("America/Guayaquil"))
    assert client.post("/slots", json={"id": "c1", "site": "UAR", "starts_at": starts_at.isoformat()}, headers=headers("uar")).status_code == 201
    assert client.post(url + "/appointment", json={"slot_id": "c1"}, headers=headers("estudiante")).status_code == 200
    body = {"reason": "No puedo asistir"}
    assert client.post(url + "/appointment/cancel", json={**body, "no_show": True}, headers=headers("estudiante")).status_code == 403
    assert client.post(url + "/appointment/cancel", json={**body, "no_show": True}, headers=headers("uar")).status_code == 409
    cancelled = client.post(url + "/appointment/cancel", json=body, headers=headers("estudiante"))
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "LISTO_PARA_RETIRO" and cancelled.json()["appointment"] is None
    assert cancelled.json()["last_cancellation"]["kind"] == "estudiante"
    assert cancelled.json()["last_cancellation"]["reason"] == "No puedo asistir"
    assert [s["id"] for s in client.get("/slots", headers=headers("estudiante")).json()] == ["c1"]
    assert client.post(url + "/appointment/cancel", json=body, headers=headers("estudiante")).status_code == 409

    # Turno ya ocurrido: solo cabe registrar la inasistencia.
    assert client.post(url + "/appointment", json={"slot_id": "c1"}, headers=headers("estudiante")).status_code == 200
    store.slots["c1"]["starts_at"] = datetime.now(timezone.utc) - timedelta(minutes=5)
    late = client.post(url + "/appointment/cancel", json=body, headers=headers("estudiante"))
    assert late.status_code == 409 and "la UAR registrará la inasistencia" in late.json()["detail"]
    late_uar = client.post(url + "/appointment/cancel", json=body, headers=headers("uar"))
    assert late_uar.status_code == 409 and "registre la inasistencia" in late_uar.json()["detail"]
    no_show = client.post(url + "/appointment/cancel", json={"reason": "No se presentó", "no_show": True}, headers=headers("uar"))
    assert no_show.status_code == 200 and no_show.json()["history"][-1]["action"] == "inasistencia"
    seen = client.get(url, headers=headers("estudiante")).json()["last_cancellation"]
    assert seen["kind"] == "inasistencia" and seen["reason"] == "No se presentó"


def test_closure_cancels_existing_appointments(client):
    url = ready(client)
    day = _next_working_day()
    starts_at = datetime.combine(day, time(9, 0), ZoneInfo("America/Guayaquil"))
    client.post("/slots", json={"id": "k1", "site": "UAR", "starts_at": starts_at.isoformat()}, headers=headers("uar"))
    client.post(url + "/appointment", json={"slot_id": "k1"}, headers=headers("estudiante"))
    # La vista previa cuenta los turnos sin cancelarlos y avisa si la sede no existe.
    target = {"day": day.isoformat(), "site": "UAR"}
    preview = client.post("/calendar/closures/preview", json=target, headers=headers("uar"))
    assert preview.status_code == 200 and preview.json()["appointments"] == 1 and preview.json()["known_site"] is True
    assert client.get(url, headers=headers("uar")).json()["state"] == "TURNO_AGENDADO"
    typo = client.post("/calendar/closures/preview", json={**target, "site": "UAR Matriz"}, headers=headers("uar")).json()
    assert typo["known_site"] is False and typo["appointments"] == 0
    assert client.post("/calendar/closures/preview", json=target, headers=headers("estudiante")).status_code == 403
    closure = client.post("/calendar/closures", json={"day": day.isoformat(), "site": "UAR", "reason": "Corte de luz"}, headers=headers("uar"))
    assert closure.status_code == 201
    assert closure.json()["cancelled_appointments"] == [{"case_id": url.rsplit("/", 1)[1], "slot_id": "k1"}]
    case = client.get(url, headers=headers("uar")).json()
    assert case["state"] == "LISTO_PARA_RETIRO"
    assert [h["action"] for h in case["history"][-2:]] == ["cita_cancelada", "aviso_simulado"]
    notice = client.get(url, headers=headers("estudiante")).json()["last_cancellation"]
    assert notice["kind"] == "cierre" and notice["reason"] == "Cierre de sede: Corte de luz"
    assert {"day": day.isoformat(), "site": "UAR", "reason": "Corte de luz", "fuente": "manual"} in client.get("/calendar/closures", headers=headers("uar")).json()
    assert client.get("/calendar/closures", headers=headers("estudiante")).status_code == 403


def test_pdf_uploads_require_pdf_signature(client):
    student = headers("estudiante")
    cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=student).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": True}, headers=headers("director"))
    client.post(url + "/review/uar", json={"approved": True}, headers=headers("uar"))
    fake = {"kind": "resolucion", "content": "no soy un pdf", "media_type": "application/pdf"}
    response = client.post(url + "/documents", json=fake, headers=headers("senescyt"))
    assert response.status_code == 422 and "%PDF-" in response.text


def test_slots_need_a_holiday_calendar_for_the_year(client):
    starts_at = datetime(2029, 5, 28, 10, 0, tzinfo=ZoneInfo("America/Guayaquil"))
    response = client.post("/slots", json={"id": "y2029", "site": "UAR", "starts_at": starts_at.isoformat()}, headers=headers("uar"))
    assert response.status_code == 422 and "2029" in response.json()["detail"]


def test_memory_lists_demo_director_for_assignment(client):
    directors = client.get("/directors", headers=headers("uar")).json()
    assert {"id": "director-demo", "username": "director-demo", "display_name": "director-demo"} in directors
    assert client.get("/directors", headers=headers("estudiante")).status_code == 403
