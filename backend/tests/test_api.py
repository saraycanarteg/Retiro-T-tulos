from datetime import datetime, timedelta, timezone
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.main import app, store


@pytest.fixture
def client():
    store.cases.clear()
    store.slots.clear()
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
    assert client.post(url + "/documents", json={"kind": "resolucion", "content": content, "expected_hash": digest}, headers=external).status_code == 201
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
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    for slot in ("s1", "s2"):
        assert client.post("/slots", json={"id": slot, "site": "UAR", "starts_at": future}, headers=headers("uar")).status_code == 201
    assert client.post(url + "/appointment", json={"slot_id": "s1"}, headers=headers("estudiante")).status_code == 200
    assert client.post(url + "/appointment", json={"slot_id": "s2"}, headers=headers("uar")).status_code == 422
    assert client.post(url + "/appointment", json={"slot_id": "s2", "reason": "Cambio"}, headers=headers("uar")).status_code == 200
    assert client.post(url + "/deliver", json={"identity_checked": False}, headers=headers("uar")).status_code == 409
    assert client.post(url + "/deliver", json={"identity_checked": True}, headers=headers("uar")).status_code == 200
    assert client.post(url + "/deliver", json={"identity_checked": True}, headers=headers("uar")).status_code == 409

