from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.main import app, store
from app.memory_backend import NATIONAL_HOLIDAYS_2027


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
    cid = client.post("/cases", json={"career": "Sistemas"}, headers=student).json()["id"]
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
    assert client.post(url + "/documents", json={"kind": "resolucion", "content": "demo", "expected_hash": "0"*64}, headers=headers("senescyt")).status_code == 422
    assert client.get(url, headers=headers("senescyt")).status_code == 403


def test_booking_and_delivery(client):
    url = ready(client)
    local_day = datetime.now(ZoneInfo("America/Guayaquil")).date() + timedelta(days=1)
    while local_day.weekday() >= 5 or local_day in NATIONAL_HOLIDAYS_2027:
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
    while closed_day.weekday() >= 5 or closed_day in NATIONAL_HOLIDAYS_2027:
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
    while starts_at.weekday() >= 5 or starts_at.date() in NATIONAL_HOLIDAYS_2027:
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
    c1 = client.post("/cases", json={"career": "Software"}, headers=headers("estudiante", "est-a")).json()["id"]
    c2 = client.post("/cases", json={"career": "Civil"}, headers=headers("estudiante", "est-b")).json()["id"]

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
    cid = client.post("/cases", json={"career": "Software"}, headers=est).json()["id"]

    prov = client.get(f"/cases/{cid}/provisional-copy", headers=est)
    assert prov.status_code == 200
    assert "no-store" in prov.headers.get("cache-control", "")
    assert prov.json()["valid_for_official_use"] is False
    assert client.get(f"/cases/{cid}/provisional-copy", headers=headers("estudiante", "otro")).status_code == 404
    assert client.get(f"/cases/{cid}/provisional-copy", headers=headers("senescyt")).status_code == 403

    # Al recibirse resolución legalizada, la copia provisional deja de estar disponible (410).
    assert client.post(f"/cases/{cid}/review/curricular", json={"approved": True}, headers=headers("director")).status_code == 200
    assert client.post(f"/cases/{cid}/review/uar", json={"approved": True}, headers=uar).status_code == 200
    payload = "resolucion oficial"
    assert client.post(
        f"/cases/{cid}/documents",
        json={"kind": "resolucion", "content": payload, "expected_hash": sha256(payload.encode()).hexdigest()},
        headers=headers("senescyt"),
    ).status_code == 201
    assert client.get(f"/cases/{cid}/provisional-copy", headers=est).status_code == 410

    assert client.get("/audit/verify", headers=est).status_code == 403
    assert client.get("/audit/verify", headers=uar).json()["valid"] is True
