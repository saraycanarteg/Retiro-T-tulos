from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def headers(role):
    return {"X-Demo-User": role, "X-Demo-Role": role}


@pytest.mark.parametrize("options, expected_status", [
    ({"profile": "sha256-v1"}, 422),
    ({"signature_status": "FALLIDA"}, 422),
    ({"certificate_status": "REVOCADO"}, 422),
    ({"certificate_status": "PENDIENTE_REVOCACION"}, 201),
    ({"issuer": "DESCONOCIDO"}, 201),
])
def test_resolucion_sin_verificacion_valida_no_confirma(options, expected_status):
    with TestClient(create_app(demo=True)) as client:
        director, uar, external = map(headers, ("director", "uar", "senescyt"))
        # Un estudiante por caso: el almacén demo es compartido y no admite duplicados activos.
        student = {"X-Demo-User": f"estudiante-{uuid4()}", "X-Demo-Role": "estudiante"}
        cid = client.post("/cases", json={"career": "Ingeniería en Sistemas"}, headers=student).json()["id"]
        url = f"/cases/{cid}"
        assert client.post(url + "/review/curricular", json={"approved": True}, headers=director).status_code == 200
        assert client.post(url + "/review/uar", json={"approved": True}, headers=uar).status_code == 200
        content = "resolucion sintetica"
        response = client.post(url + "/documents", headers=external, json={
            "kind": "resolucion", "content": content,
            "expected_hash": sha256(content.encode()).hexdigest(), **options,
        })
        assert response.status_code == expected_status, response.text
        assert client.post(url + "/confirm", headers=uar).status_code == 409
        assert client.get(url, headers=student).json()["state"] == "EN_LEGALIZACION"
