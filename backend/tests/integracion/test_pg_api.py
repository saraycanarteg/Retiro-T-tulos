"""Pruebas de integración de la API sobre PostgreSQL (C6)."""
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.auditoria.service import verify_audit_chain
from app.modules.identidad.passwords import hash_password

PASSWORD = "Clave-segura-2026"


def _seed_user(engine, username, rol, activo=True, password=PASSWORD):
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios "
                "(usuario, nombre_visible, password_hash, activo) "
                "VALUES (:u, :u, :p, :a) RETURNING id"
            ),
            {"u": username, "p": hash_password(password), "a": activo},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                "VALUES (:u, :r)"
            ),
            {"u": uid, "r": rol},
        )
    return str(uid)


def _login(client, username, password=PASSWORD):
    response = client.post(
        "/auth/login", json={"usuario": username, "password": password}
    )
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return token, {"Authorization": f"Bearer {token}"}


def _users(engine):
    return {
        "est1": _seed_user(engine, "est1", "estudiante"),
        "est2": _seed_user(engine, "est2", "estudiante"),
        "director": _seed_user(engine, "dir1", "director"),
        "uar": _seed_user(engine, "uar1", "uar"),
        "senescyt": _seed_user(engine, "sen1", "senescyt"),
    }


def test_flujo_completo_por_api_con_rbac_sesiones_y_auditoria(db_engine, pg_client):
    client = pg_client
    users = _users(db_engine)
    est1_token, est1 = _login(client, "est1")
    _, est2 = _login(client, "est2")
    _, director = _login(client, "dir1")
    _, uar = _login(client, "uar1")
    _, senescyt = _login(client, "sen1")

    # 1. Estudiante crea solicitud; otro estudiante no puede verla (404 uniforme).
    response = client.post(
        "/cases", json={"career": "Ingeniería de Software"}, headers=est1
    )
    assert response.status_code == 201, response.text
    case = response.json()
    cid = case["id"]
    assert case["state"] == "SOLICITADO"
    assert case["career"] == "Ingeniería de Software"
    assert client.get(f"/cases/{cid}", headers=est2).status_code == 404
    assert client.get(f"/cases/{cid}", headers=est1).status_code == 200
    assert client.get("/cases/no-es-uuid", headers=est1).status_code == 404
    assert client.post("/cases", json={"career": "X"}, headers=director).status_code == 403

    # 2. Director revisa currículo; no puede subir archivos ni revisar UAR.
    assert (
        client.post(
            f"/cases/{cid}/review/curricular",
            json={"approved": False, "reason": ""},
            headers=director,
        ).status_code
        == 422
    )
    response = client.post(
        f"/cases/{cid}/review/curricular",
        json={"approved": True},
        headers=director,
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "CURRICULO_APROBADO"
    assert (
        client.post(
            f"/cases/{cid}/documents",
            json={"kind": "acta", "content": "acta"},
            headers=director,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/cases/{cid}/review/uar", json={"approved": True}, headers=est1
        ).status_code
        == 403
    )

    # 3. UAR revisa requisitos y pasa a legalización; confirmar antes falla.
    response = client.post(
        f"/cases/{cid}/review/uar", json={"approved": True}, headers=uar
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "EN_LEGALIZACION"
    assert client.post(f"/cases/{cid}/confirm", headers=uar).status_code == 409

    # 4. SENESCYT no puede leer el expediente ni subir otro tipo; UAR no deposita resoluciones.
    assert client.get(f"/cases/{cid}", headers=senescyt).status_code == 403
    assert (
        client.post(
            f"/cases/{cid}/documents",
            json={"kind": "acta", "content": "acta"},
            headers=senescyt,
        ).status_code
        == 403
    )
    resolution = "resolución ficticia de prueba"
    resolution_hash = sha256(resolution.encode("utf-8")).hexdigest()
    assert (
        client.post(
            f"/cases/{cid}/documents",
            json={
                "kind": "resolucion",
                "content": resolution,
                "expected_hash": "0" * 64,
            },
            headers=senescyt,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/cases/{cid}/documents",
            json={
                "kind": "resolucion",
                "content": resolution,
                "expected_hash": resolution_hash,
            },
            headers=uar,
        ).status_code
        == 403
    )
    response = client.post(
        f"/cases/{cid}/documents",
        json={
            "kind": "resolucion",
            "content": resolution,
            "expected_hash": resolution_hash,
        },
        headers=senescyt,
    )
    assert response.status_code == 201, response.text
    assert response.json()["state"] == "PENDIENTE_CONFIRMACION_DEMO"
    # Reenvío idéntico de resolución: duplicado.
    assert (
        client.post(
            f"/cases/{cid}/documents",
            json={
                "kind": "resolucion",
                "content": resolution,
                "expected_hash": resolution_hash,
            },
            headers=senescyt,
        ).status_code
        == 409
    )
    assert (
        client.post(f"/cases/{cid}/confirm", headers=uar).status_code == 200
    )
    assert client.get(f"/cases/{cid}", headers=uar).json()["state"] == "LISTO_PARA_RETIRO"

    # 5. Agenda: horario/feriado/fin de semana, cierre, listado y reserva/reagendamiento.
    slot = {
        "id": "s1",
        "site": "Matriz",
        "starts_at": "2027-01-04T10:00:00-05:00",
        "duration_minutes": 60,
    }
    assert client.post("/slots", json=slot, headers=uar).status_code == 201
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "s1"},
            headers=uar,
        ).status_code
        == 409
    )
    for bad_id, starts_at in (
        ("feriado", "2027-01-01T10:00:00-05:00"),
        ("sabado", "2027-01-02T10:00:00-05:00"),
        ("temprano", "2027-01-04T06:30:00-05:00"),
        ("tarde", "2027-01-04T15:30:00-05:00"),
    ):
        assert (
            client.post(
                "/slots",
                json={**slot, "id": bad_id, "starts_at": starts_at},
                headers=uar,
            ).status_code
            == 422
        ), bad_id
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "s2", "starts_at": "2027-01-05T10:00:00-05:00"},
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "s3", "starts_at": "2027-01-07T10:00:00-05:00"},
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/calendar/closures",
            json={"day": "2027-01-07", "site": "Matriz", "reason": "Cierre local"},
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "cerrado", "starts_at": "2027-01-07T11:00:00-05:00"},
            headers=uar,
        ).status_code
        == 422
    )
    disponibles = client.get("/slots", headers=est1)
    assert disponibles.status_code == 200
    ids = {item["id"] for item in disponibles.json()}
    assert {"s1", "s2"} <= ids
    assert "s3" not in ids and "cerrado" not in ids

    response = client.post(
        f"/cases/{cid}/appointment", json={"slot_id": "s1"}, headers=est1
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "TURNO_AGENDADO"
    assert response.json()["appointment"] == "s1"
    # Reagendar sin motivo -> 422; con motivo -> cambia a s2 y conserva historial.
    assert (
        client.post(
            f"/cases/{cid}/appointment", json={"slot_id": "s2"}, headers=est1
        ).status_code
        == 422
    )
    response = client.post(
        f"/cases/{cid}/appointment",
        json={"slot_id": "s2", "reason": "Cambio de fecha"},
        headers=est1,
    )
    assert response.status_code == 200, response.text
    assert response.json()["appointment"] == "s2"
    with db_engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM agenda.reagendamientos")
        ).scalar_one() == 1
        assert conn.execute(
            text(
                "SELECT count(*) FROM agenda.citas "
                "WHERE expediente_id = CAST(:e AS uuid) AND estado = 'ACTIVA'"
            ),
            {"e": cid},
        ).scalar_one() == 1

    # 6. Entrega por familiar y constancia UAR; segunda entrega bloqueada.
    assert (
        client.post(
            f"/cases/{cid}/deliver",
            json={"identity_checked": False, "recipient": "familiar"},
            headers=uar,
        ).status_code
        == 409
    )
    response = client.post(
        f"/cases/{cid}/deliver",
        json={"identity_checked": True, "recipient": "familiar"},
        headers=uar,
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "PENDIENTE_CONSTANCIA_ENTREGA"
    assert response.json()["recipient"] == "familiar"
    cert = {"content": "constancia ficticia", "file_name": "constancia.pdf"}
    assert (
        client.post(
            f"/cases/{cid}/delivery-certificate", json=cert, headers=est1
        ).status_code
        == 403
    )
    response = client.post(
        f"/cases/{cid}/delivery-certificate", json=cert, headers=uar
    )
    assert response.status_code == 201, response.text
    assert response.json()["state"] == "ENTREGADO"
    final = client.get(f"/cases/{cid}", headers=uar).json()
    assert final["state"] == "ENTREGADO"
    assert final["recipient"] == "familiar"
    assert final["delivery_certificate"]["file_name"] == "constancia.pdf"
    assert {d["kind"] for d in final["documents"]} >= {
        "resolucion",
        "constancia_entrega",
    }
    actions = [h["action"] for h in final["history"]]
    assert "solicitud" in actions and "cita" in actions and "entrega" in actions
    assert client.post(
        f"/cases/{cid}/deliver",
        json={"identity_checked": True, "recipient": "familiar"},
        headers=uar,
    ).status_code == 409

    # 7. La cadena de auditoría completa sigue siendo válida.
    with Session(db_engine) as session:
        result = verify_audit_chain(session)
    assert result.valid is True
    assert result.total >= 10
    assert result.broken_seq is None

    # 8. El token de est1 sigue siendo válido como Bearer y /auth/me responde.
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {est1_token}"})
    assert me.status_code == 200
    assert me.json() == {"id": users["est1"], "rol": "estudiante"}


def test_login_logout_cookie_y_token_revocado(db_engine, pg_client):
    client = pg_client
    _seed_user(db_engine, "est_sesion", "estudiante")
    _seed_user(db_engine, "inactivo", "estudiante", activo=False)

    assert (
        client.post(
            "/auth/login",
            json={"usuario": "est_sesion", "password": "incorrecta-123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login",
            json={"usuario": "no-existe", "password": PASSWORD},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login", json={"usuario": "inactivo", "password": PASSWORD}
        ).status_code
        == 401
    )

    response = client.post(
        "/auth/login", json={"usuario": "est_sesion", "password": PASSWORD}
    )
    assert response.status_code == 200
    token = response.json()["token"]
    assert response.json()["rol"] == "estudiante"
    assert response.cookies.get("sesion") == token
    # La cookie HttpOnly autentica sin cabeceras.
    me = client.get("/auth/me")
    assert me.status_code == 200 and me.json()["rol"] == "estudiante"
    # Bearer también funciona.
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )
    # Logout revoca la sesión y limpia cookie; el token ya no sirve.
    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me").status_code == 401
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )


def test_sin_credenciales_devuelve_401_y_demo_headers_siguen_en_pg(db_engine, pg_client):
    client = pg_client
    uid = _seed_user(db_engine, "demo_user", "uar")
    assert client.get("/slots").status_code == 401
    assert client.get("/auth/login").status_code == 405
    # Cabeceras demo con usuario/rol reales siguen funcionando en PostgreSQL.
    response = client.get(
        "/slots",
        headers={"X-Demo-User": uid, "X-Demo-Role": "uar"},
    )
    assert response.status_code == 200
    # Rol no asignado -> 403; usuario inexistente -> 401.
    assert (
        client.get(
            "/slots",
            headers={"X-Demo-User": uid, "X-Demo-Role": "director"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/slots",
            headers={"X-Demo-User": "no-existe", "X-Demo-Role": "uar"},
        ).status_code
        == 401
    )
