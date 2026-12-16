from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256, sha384
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.clock import set_now
from app.main import NATIONAL_HOLIDAYS_2027, app, store


@pytest.fixture
def client():
    set_now(None)
    store.reset()
    with TestClient(app) as c:
        yield c
    set_now(None)


def headers(role, user=None):
    return {"X-Demo-Role": role, "X-Demo-User": user or role}


def next_business_day(days_ahead=1):
    day = datetime.now(ZoneInfo("America/Guayaquil")).date() + timedelta(days=days_ahead)
    while day.weekday() >= 5 or day in NATIONAL_HOLIDAYS_2027:
        day += timedelta(days=1)
    return day


def ready(client):
    student, director, uar, external = map(headers, ("estudiante", "director", "uar", "senescyt"))
    cid = client.post("/cases", json={"career": "Sistemas"}, headers=student).json()["id"]
    url = "/cases/" + cid
    assert client.post(url + "/review/curricular", json={"approved": True}, headers=director).status_code == 200
    assert client.post(url + "/review/uar", json={"approved": True}, headers=uar).status_code == 200
    content = "resolucion ficticia"
    digest = sha256(content.encode()).hexdigest()
    assert client.post(
        url + "/documents",
        json={"kind": "resolucion", "content": content, "expected_hash": digest},
        headers=external,
    ).status_code == 201
    assert client.post(url + "/confirm", headers=uar).status_code == 200
    return url


def test_health_and_permissions(client):
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["active_crypto_profile"] == "espe-demo-v1"
    cid = client.post("/cases", json={"career": "Sistemas"}, headers=headers("estudiante", "a")).json()["id"]
    assert client.get("/cases/" + cid, headers=headers("estudiante", "b")).status_code == 404
    assert client.post("/cases/" + cid + "/documents", json={"kind": "acta", "content": "demo"}, headers=headers("director")).status_code == 403


def test_invalid_transition(client):
    cid = client.post("/cases", json={"career": "Sistemas"}, headers=headers("estudiante")).json()["id"]
    assert client.post("/cases/" + cid + "/confirm", headers=headers("uar")).status_code == 409


def test_hash_and_external_access(client):
    cid = client.post("/cases", json={"career": "Sistemas"}, headers=headers("estudiante")).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": True}, headers=headers("director"))
    client.post(url + "/review/uar", json={"approved": True}, headers=headers("uar"))
    assert client.post(url + "/documents", json={"kind": "resolucion", "content": "demo", "expected_hash": "0" * 64}, headers=headers("senescyt")).status_code == 422
    assert client.get(url, headers=headers("senescyt")).status_code == 403
    # El fallo bloquea confirmación pero permite recarga autenticada válida.
    assert client.get(url, headers=headers("uar")).json()["state"] == "VERIFICACION_FALLIDA"
    assert client.post(url + "/confirm", headers=headers("uar")).status_code == 409
    valid_digest = sha256(b"resolucion corregida").hexdigest()
    assert client.post(
        url + "/documents",
        json={"kind": "resolucion", "content": "resolucion corregida", "expected_hash": valid_digest},
        headers=headers("senescyt"),
    ).status_code == 201


def test_booking_and_delivery(client):
    url = ready(client)
    local_day = next_business_day(1)
    future = datetime.combine(local_day, time(10, 0), ZoneInfo("America/Guayaquil")).isoformat()
    for slot in ("s1", "s2"):
        assert client.post("/slots", json={"id": slot, "site": "UAR", "starts_at": future}, headers=headers("uar")).status_code == 201
    assert client.post(url + "/appointment", json={"slot_id": "s1"}, headers=headers("estudiante")).status_code == 200
    assert client.post(url + "/appointment", json={"slot_id": "s2"}, headers=headers("uar")).status_code == 422
    assert client.post(url + "/appointment", json={"slot_id": "s2", "reason": "Cambio"}, headers=headers("uar")).status_code == 200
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
    closed_day = next_business_day(1)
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
    local_day = next_business_day(2)
    starts_at = datetime.combine(local_day, time(10, 0), ZoneInfo("America/Guayaquil"))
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
    cert = {"content": "constancia ficticia", "file_name": "constancia.pdf"}
    denied = client.post(url + "/delivery-certificate", json=cert, headers=headers("estudiante"))
    assert denied.status_code == 403
    uploaded = client.post(url + "/delivery-certificate", json=cert, headers=headers("uar"))
    assert uploaded.status_code == 201
    assert uploaded.json()["state"] == "ENTREGADO"


def test_provisional_copy_visible_before_resolution_and_revoked_after(client):
    student = headers("estudiante", "est-1")
    other_student = headers("estudiante", "est-2")
    director = headers("director")
    uar = headers("uar")
    external = headers("senescyt")

    cid = client.post("/cases", json={"career": "Software"}, headers=student).json()["id"]
    url = "/cases/" + cid
    assert client.get(url + "/provisional-copy", headers=student).status_code == 409

    client.post(url + "/review/curricular", json={"approved": True}, headers=director)
    client.post(url + "/review/uar", json={"approved": True}, headers=uar)

    assert client.get(url + "/provisional-copy", headers=other_student).status_code == 404
    assert client.get(url + "/provisional-copy", headers=external).status_code == 403

    provisional = client.get(url + "/provisional-copy", headers=student)
    assert provisional.status_code == 200
    assert provisional.headers["cache-control"] == "no-store"
    assert "NO OFICIAL" in provisional.json()["watermark"]
    assert provisional.json()["watermark_every_page"] is True

    content = "resolucion oficial"
    digest = sha256(content.encode()).hexdigest()
    assert client.post(
        url + "/documents",
        json={"kind": "resolucion", "content": content, "expected_hash": digest},
        headers=external,
    ).status_code == 201

    revoked = client.get(url + "/provisional-copy", headers=student)
    assert revoked.status_code == 410
    assert revoked.headers["cache-control"] == "no-store"

    summary = client.get(url, headers=student).json()
    assert summary["career"] == "Software"
    assert summary["issued_at"] is not None
    assert summary["provisional_available"] is False


def test_detained_impediment_allows_resubmission_without_losing_history(client):
    student = headers("estudiante", "est-imp")
    director = headers("director")
    uar = headers("uar")

    cid = client.post("/cases", json={"career": "Mecatrónica"}, headers=student).json()["id"]
    url = "/cases/" + cid

    # Impedimento en revisión curricular y subsanación -> regresa a SOLICITADO
    detained = client.post(
        url + "/review/curricular",
        json={"approved": False, "reason": "Falta acta de inglés"},
        headers=director,
    )
    assert detained.status_code == 200
    assert detained.json()["state"] == "DETENIDO"

    resumed = client.post(
        url + "/resubmit",
        json={"note": "Certificado de inglés actualizado"},
        headers=student,
    )
    assert resumed.status_code == 200
    assert resumed.json()["state"] == "SOLICITADO"
    assert client.post(url + "/review/curricular", json={"approved": True}, headers=director).status_code == 200

    # Impedimento en revisión UAR y subsanación -> regresa a CURRICULO_APROBADO
    assert client.post(
        url + "/review/uar",
        json={"approved": False, "reason": "Falta paz y salvo biblioteca"},
        headers=uar,
    ).json()["state"] == "DETENIDO"
    resumed_uar = client.post(
        url + "/resubmit",
        json={"note": "Paz y salvo regularizado"},
        headers=student,
    )
    assert resumed_uar.status_code == 200
    assert resumed_uar.json()["state"] == "CURRICULO_APROBADO"
    assert client.post(url + "/review/uar", json={"approved": True}, headers=uar).json()["state"] == "EN_LEGALIZACION"

    history_actions = [item["action"] for item in client.get(url, headers=uar).json()["history"]]
    assert history_actions.count("subsanacion") == 2


def test_crypto_profile_agility_dual_approval_and_historical_read(client):
    student = headers("estudiante", "est-crypto")
    director = headers("director")
    uar_a = headers("uar", "uar-ana")
    uar_b = headers("uar", "uar-luis")
    external = headers("senescyt")

    # Rechaza algoritmos obsoletos (MA-09)
    obsolete = client.post("/crypto-profiles", json={
        "id": "weak-v0",
        "version": 1,
        "hash_algorithm": "SHA-1",
        "signature_algorithm": "ECDSA-P256",
    }, headers=uar_a)
    assert obsolete.status_code == 422

    # Expediente 1 emitido bajo perfil v1 (SHA-256)
    cid1 = client.post("/cases", json={"career": "Sistemas"}, headers=student).json()["id"]
    url1 = "/cases/" + cid1
    client.post(url1 + "/review/curricular", json={"approved": True}, headers=director)
    client.post(url1 + "/review/uar", json={"approved": True}, headers=uar_a)
    doc1 = client.post(
        url1 + "/documents",
        json={
            "kind": "resolucion",
            "content": "resolucion v1",
            "expected_hash": sha256(b"resolucion v1").hexdigest(),
        },
        headers=external,
    )
    assert doc1.status_code == 201
    doc1_id = doc1.json()["document"]["id"]

    # Propuesta de perfil v2 (SHA-384 + RSA-PSS-3072) y aprobación dual obligatoria
    created = client.post("/crypto-profiles", json={
        "id": "espe-demo-v2",
        "version": 2,
        "hash_algorithm": "SHA-384",
        "signature_algorithm": "RSA-PSS-3072",
    }, headers=uar_a)
    assert created.status_code == 201
    assert client.post("/crypto-profiles/espe-demo-v2/activate", headers=uar_a).status_code == 403
    activated = client.post("/crypto-profiles/espe-demo-v2/activate", headers=uar_b)
    assert activated.status_code == 200
    assert activated.json()["status"] == "active"

    # Expediente 2: rechaza downgrade a v1 y acepta v2 con SHA-384 sin cambiar flujo
    cid2 = client.post("/cases", json={"career": "Software"}, headers=student).json()["id"]
    url2 = "/cases/" + cid2
    client.post(url2 + "/review/curricular", json={"approved": True}, headers=director)
    client.post(url2 + "/review/uar", json={"approved": True}, headers=uar_a)
    downgrade = client.post(
        url2 + "/documents",
        json={
            "kind": "resolucion",
            "content": "resolucion v2",
            "expected_hash": sha256(b"resolucion v2").hexdigest(),
            "profile_id": "espe-demo-v1",
        },
        headers=external,
    )
    assert downgrade.status_code == 422

    doc2 = client.post(
        url2 + "/documents",
        json={
            "kind": "resolucion",
            "content": "resolucion v2",
            "expected_hash": sha384(b"resolucion v2").hexdigest(),
            "profile_id": "espe-demo-v2",
        },
        headers=external,
    )
    assert doc2.status_code == 201
    assert doc2.json()["verification"]["hash_algorithm"] == "SHA-384"

    # Lectura histórica dual: el documento v1 sigue siendo verificable tras migrar a v2
    hist = client.get(f"{url1}/documents/{doc1_id}/verify", headers=uar_b)
    assert hist.status_code == 200
    assert hist.json()["profile_id"] == "espe-demo-v1"
    assert hist.json()["profile_status"] == "deprecated"
    assert hist.json()["verification"]["status"] == "VALIDA"


def test_fail_closed_ocsp_blocks_confirmation_and_recovers(client):
    student = headers("estudiante", "est-ocsp")
    director = headers("director")
    uar = headers("uar")
    external = headers("senescyt")

    cid = client.post("/cases", json={"career": "Electrónica"}, headers=student).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": True}, headers=director)
    client.post(url + "/review/uar", json={"approved": True}, headers=uar)

    pending = client.post(
        url + "/documents",
        json={
            "kind": "resolucion",
            "content": "resolucion ocsp caido",
            "expected_hash": sha256(b"resolucion ocsp caido").hexdigest(),
            "revocation_status": "unavailable",
        },
        headers=external,
    )
    assert pending.status_code == 201
    assert pending.json()["state"] == "VERIFICACION_PENDIENTE_REVOCACION"
    assert client.post(url + "/confirm", headers=uar).status_code == 409

    # Certificado revocado -> 422 + VERIFICACION_FALLIDA
    revoked = client.post(
        url + "/documents",
        json={
            "kind": "resolucion",
            "content": "resolucion revocada",
            "expected_hash": sha256(b"resolucion revocada").hexdigest(),
            "revocation_status": "revoked",
        },
        headers=external,
    )
    assert revoked.status_code == 422
    assert client.get(url, headers=uar).json()["state"] == "VERIFICACION_FALLIDA"


def test_audit_chain_verify_and_tamper_detection(client):
    ready(client)
    ok = client.get("/audit/verify", headers=headers("uar"))
    assert ok.status_code == 200
    assert ok.json()["valid"] is True
    assert ok.json()["count"] >= 5

    # Simulación de alteración indebida en la bitácora (MA-10)
    store.audit_log[1]["action"] = "alterado"
    tampered = client.get("/audit/verify", headers=headers("uar")).json()
    assert tampered["valid"] is False
    assert tampered["broken_seq"] == 2


def test_deterministic_clock_and_optional_dual_uar(client, monkeypatch):
    set_now(datetime(2027, 1, 4, 8, 0, tzinfo=ZoneInfo("America/Guayaquil")))
    past_slot = datetime(2027, 1, 4, 7, 30, tzinfo=ZoneInfo("America/Guayaquil"))
    assert client.post("/slots", json={
        "id": "past", "site": "UAR", "starts_at": past_slot.isoformat()
    }, headers=headers("uar")).status_code == 422

    monkeypatch.setenv("ENFORCE_DUAL_UAR", "1")
    student = headers("estudiante", "est-dual")
    cid = client.post("/cases", json={"career": "Civil"}, headers=student).json()["id"]
    url = "/cases/" + cid
    client.post(url + "/review/curricular", json={"approved": True}, headers=headers("director"))
    client.post(url + "/review/uar", json={"approved": True}, headers=headers("uar", "uar-1"))
    client.post(
        url + "/documents",
        json={"kind": "resolucion", "content": "res dual", "expected_hash": sha256(b"res dual").hexdigest()},
        headers=headers("senescyt"),
    )
    assert client.post(url + "/confirm", headers=headers("uar", "uar-1")).status_code == 403
    assert client.post(url + "/confirm", headers=headers("uar", "uar-2")).status_code == 200
