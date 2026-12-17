"""Pruebas de integración de la API sobre PostgreSQL (C6 + endurecimiento)."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.auditoria.service import verify_audit_chain
from app.modules.identidad.passwords import hash_password

PASSWORD = "Clave-segura-2026"
PDF = "%PDF-1.4\nconstancia ficticia"
GUAYAQUIL = ZoneInfo("America/Guayaquil")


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
        "director2": _seed_user(engine, "dir2", "director"),
        "uar": _seed_user(engine, "uar1", "uar"),
        "senescyt": _seed_user(engine, "sen1", "senescyt"),
    }


def _next_weekday(day: date, skip: set[date] | None = None) -> date:
    skip = skip or set()
    while day.weekday() >= 5 or day in skip:
        day += timedelta(days=1)
    return day


def _future_weekday(offset_days: int = 10) -> date:
    return _next_weekday(datetime.now(GUAYAQUIL).date() + timedelta(days=offset_days))


def _local_slot(day: date, hour: str = "10:00:00") -> str:
    return f"{day.isoformat()}T{hour}-05:00"


def _assign_career_director(client, uar_headers, career: str, director_id: str):
    response = client.put(
        f"/careers/{quote(career, safe='')}/director",
        json={"director_id": director_id},
        headers=uar_headers,
    )
    assert response.status_code == 200, response.text


def test_emision_exige_perfil_con_firma(db_engine, pg_client):
    users = _users(db_engine)
    _, student = _login(pg_client, "est1")
    _, director = _login(pg_client, "dir1")
    _, uar = _login(pg_client, "uar1")
    _, external = _login(pg_client, "sen1")
    career = "Sistemas A4"
    _assign_career_director(pg_client, uar, career, users["director"])
    cid = pg_client.post("/cases", json={"career": career}, headers=student).json()["id"]
    url = f"/cases/{cid}"
    for stage, actor in (("curricular", director), ("uar", uar)):
        response = pg_client.post(url + f"/review/{stage}", json={"approved": True}, headers=actor)
        assert response.status_code == 200, response.text
    content = "resolucion sintetica A4"
    document = {"kind": "resolucion", "content": content,
                "expected_hash": sha256(content.encode()).hexdigest()}
    rejected = pg_client.post(url + "/documents", headers=external,
                              json={**document, "profile": "sha256-v1"})
    assert rejected.status_code == 422, rejected.text
    assert pg_client.post(url + "/confirm", headers=uar).status_code == 409
    accepted = pg_client.post(url + "/documents", headers=external, json=document)
    assert accepted.status_code == 201, accepted.text
    assert pg_client.post(url + "/confirm", headers=uar).status_code == 200


def test_flujo_completo_por_api_con_rbac_sesiones_y_auditoria(db_engine, pg_client):
    client = pg_client
    users = _users(db_engine)
    est1_token, est1 = _login(client, "est1")
    _, est2 = _login(client, "est2")
    _, director = _login(client, "dir1")
    _, director2 = _login(client, "dir2")
    _, uar = _login(client, "uar1")
    _, senescyt = _login(client, "sen1")
    career = "Ingeniería de Software"

    # 0. UAR asigna director a la carrera antes de crear el expediente.
    _assign_career_director(client, uar, career, users["director"])
    assert (
        client.put(
            f"/careers/{quote(career, safe='')}/director",
            json={"director_id": users["est2"]},
            headers=uar,
        ).status_code
        == 422
    )

    # 1. Estudiante crea solicitud; otro estudiante y otro director no pueden verla.
    response = client.post("/cases", json={"career": career}, headers=est1)
    assert response.status_code == 201, response.text
    case = response.json()
    cid = case["id"]
    assert case["state"] == "SOLICITADO"
    assert case["career"] == career
    assert client.get(f"/cases/{cid}", headers=est2).status_code == 404
    assert client.get(f"/cases/{cid}", headers=director2).status_code == 404
    assert client.get(f"/cases/{cid}", headers=est1).status_code == 200
    assert client.get("/cases/no-es-uuid", headers=est1).status_code == 404
    assert client.post("/cases", json={"career": "   "}, headers=est1).status_code == 422
    assert client.post("/cases", json={"career": "X"}, headers=director).status_code == 403
    assert (
        client.post(
            f"/cases/{cid}/review/curricular",
            json={"approved": True},
            headers=director2,
        ).status_code
        == 404
    )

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

    # 4. SENESCYT no lee expedientes ni sube otro tipo; UAR no deposita resoluciones.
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
    assert client.post(f"/cases/{cid}/confirm", headers=uar).status_code == 200
    assert client.get(f"/cases/{cid}", headers=uar).json()["state"] == "LISTO_PARA_RETIRO"

    # 5. Calendario versionado por API + agenda (fechas futuras dinámicas).
    holiday = _future_weekday(10)
    s1_day = _next_weekday(holiday + timedelta(days=1), {holiday})
    s2_day = _next_weekday(s1_day + timedelta(days=1), {holiday})
    closed_day = _next_weekday(s2_day + timedelta(days=1), {holiday})
    anio = s1_day.year
    version = client.post(
        "/calendar/versions",
        json={
            "anio": anio,
            "fuente": "Prueba integración",
            "feriados": [
                {
                    "fecha": holiday.isoformat(),
                    "tipo": "nacional",
                    "ambito": "nacional",
                    "motivo": "Feriado de prueba",
                }
            ],
        },
        headers=uar,
    )
    assert version.status_code == 201, version.text
    assert version.json()["estado"] == "borrador"
    published = client.post(
        f"/calendar/versions/{version.json()['id']}/publish", headers=uar
    )
    assert published.status_code == 200, published.text
    assert published.json()["estado"] == "vigente"

    slot = {
        "id": "s1",
        "site": "Matriz",
        "starts_at": _local_slot(s1_day),
        "duration_minutes": 60,
    }
    assert client.post("/slots", json=slot, headers=uar).status_code == 201
    assert client.post("/slots", json=slot, headers=uar).status_code == 409
    assert client.post("/slots", json={**slot, "id": "   "}, headers=uar).status_code == 422
    for bad_id, starts_at in (
        ("feriado", _local_slot(holiday)),
        ("sabado", _local_slot(holiday + timedelta(days=(5 - holiday.weekday()) % 7 or 7))),
        ("temprano", _local_slot(s1_day, "06:30:00")),
        ("tarde", _local_slot(s1_day, "15:30:00")),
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
            json={**slot, "id": "s2", "starts_at": _local_slot(s2_day)},
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "s3", "starts_at": _local_slot(closed_day)},
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/calendar/closures",
            json={
                "day": closed_day.isoformat(),
                "site": "Matriz",
                "reason": "Cierre local",
            },
            headers=uar,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/calendar/closures",
            json={
                "day": closed_day.isoformat(),
                "site": "Matriz",
                "reason": "   ",
            },
            headers=uar,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/slots",
            json={**slot, "id": "cerrado", "starts_at": _local_slot(closed_day, "11:00:00")},
            headers=uar,
        ).status_code
        == 422
    )
    disponibles = client.get("/slots", headers=est1)
    assert disponibles.status_code == 200
    items = {item["id"]: item for item in disponibles.json()}
    assert {"s1", "s2"} <= set(items)
    assert "s3" not in items and "cerrado" not in items
    assert set(items["s1"]) == {"id", "site", "starts_at", "duration_minutes"}

    response = client.post(
        f"/cases/{cid}/appointment", json={"slot_id": "s1"}, headers=est1
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "TURNO_AGENDADO"
    assert response.json()["appointment"] == "s1"
    # Mismo cupo: idempotente y sin evento duplicado.
    before_cita_events = sum(
        1
        for h in client.get(f"/cases/{cid}", headers=uar).json()["history"]
        if h["action"] == "cita"
    )
    again = client.post(
        f"/cases/{cid}/appointment", json={"slot_id": "s1"}, headers=est1
    )
    assert again.status_code == 200 and again.json()["appointment"] == "s1"
    after_cita_events = sum(
        1
        for h in client.get(f"/cases/{cid}", headers=uar).json()["history"]
        if h["action"] == "cita"
    )
    assert after_cita_events == before_cita_events == 1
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
    slot = response.json()["appointment_slot"]
    assert slot["id"] == "s2" and slot["site"] and slot["starts_at"]
    listed = client.get("/cases", headers=est1).json()
    assert next(c for c in listed if c["id"] == cid)["appointment_slot"] == slot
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

    # 6. Entrega rechazada queda auditada; entrega familiar + constancia PDF válida.
    assert (
        client.post(
            f"/cases/{cid}/deliver",
            json={
                "identity_checked": False,
                "recipient": "familiar",
                "reason": "No presentó autorización",
            },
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
    assert response.json()["appointment"] is None
    assert response.json()["appointment_slot"] is None
    cert = {"content": PDF, "file_name": "constancia.pdf"}
    for bad_cert in (
        {"content": "no es pdf", "file_name": "constancia.pdf"},
        {"content": "%PDF-1.4\nx", "file_name": "constancia.exe"},
    ):
        assert (
            client.post(
                f"/cases/{cid}/delivery-certificate", json=bad_cert, headers=uar
            ).status_code
            == 422
        )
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
    assert final["delivery_certificate"]["sha256"] == sha256(PDF.encode()).hexdigest()
    assert {d["kind"] for d in final["documents"]} >= {
        "resolucion",
        "constancia_entrega",
    }
    actions = [h["action"] for h in final["history"]]
    assert "solicitud" in actions and "cita" in actions and "entrega" in actions
    assert "entrega_rechazada" in actions
    assert client.post(
        f"/cases/{cid}/deliver",
        json={"identity_checked": True, "recipient": "familiar"},
        headers=uar,
    ).status_code == 409

    # 7. Cadena de auditoría completa válida y /auth/me con Bearer.
    with Session(db_engine) as session:
        result = verify_audit_chain(session)
    assert result.valid is True
    assert result.total >= 12
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {est1_token}"})
    assert me.status_code == 200
    assert me.json() == {"id": users["est1"], "rol": "estudiante"}


def test_detenido_se_reingresa_y_conserva_historial(db_engine, pg_client):
    client = pg_client
    users = _users(db_engine)
    _, est = _login(client, "est1")
    _, director = _login(client, "dir1")
    _, uar = _login(client, "uar1")
    career = "Carrera Reingreso"
    _assign_career_director(client, uar, career, users["director"])
    cid = client.post("/cases", json={"career": career}, headers=est).json()["id"]

    assert client.post(f"/cases/{cid}/resubmit", headers=est).status_code == 409
    response = client.post(
        f"/cases/{cid}/review/curricular",
        json={"approved": False, "reason": "Falta acta"},
        headers=director,
    )
    assert response.status_code == 200 and response.json()["state"] == "DETENIDO"
    assert client.post(f"/cases/{cid}/resubmit", headers=uar).status_code == 403
    response = client.post(f"/cases/{cid}/resubmit", headers=est)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "SOLICITADO"
    assert response.json()["reason"] == ""
    assert (
        client.post(
            f"/cases/{cid}/review/curricular",
            json={"approved": True},
            headers=director,
        ).json()["state"]
        == "CURRICULO_APROBADO"
    )
    response = client.post(
        f"/cases/{cid}/review/uar",
        json={"approved": False, "reason": "Falta certificado"},
        headers=uar,
    )
    assert response.status_code == 200 and response.json()["state"] == "DETENIDO"
    response = client.post(f"/cases/{cid}/resubmit", headers=est)
    assert response.status_code == 200
    assert response.json()["state"] == "CURRICULO_APROBADO"
    assert (
        client.post(
            f"/cases/{cid}/review/uar", json={"approved": True}, headers=uar
        ).json()["state"]
        == "EN_LEGALIZACION"
    )
    history = client.get(f"/cases/{cid}", headers=uar).json()["history"]
    reingresos = [h for h in history if h["action"] == "reingreso"]
    assert [h["etapa"] for h in reingresos] == ["curricular", "uar"]
    with db_engine.connect() as conn:
        assert conn.execute(
            text(
                "SELECT count(*) FROM expedientes.revisiones "
                "WHERE expediente_id = CAST(:e AS uuid)"
            ),
            {"e": cid},
        ).scalar_one() == 4


def test_solicitud_exige_catalogo_ces_vigente_y_bloquea_duplicados(
    db_engine, pg_client
):
    client = pg_client
    _users(db_engine)
    _, est = _login(client, "est1")
    career = "Carrera CES vigente"
    unapproved_career = "Carrera CES no vigente"
    unknown = client.post(
        "/cases", json={"career": "Carrera no registrada"}, headers=est
    )
    assert unknown.status_code == 422

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre, ces_estado) "
                "VALUES (:valid, 'vigente'), (:invalid, 'no_vigente')"
            ),
            {"valid": career, "invalid": unapproved_career},
        )

    created = client.post("/cases", json={"career": career}, headers=est)
    assert created.status_code == 201, created.text
    case_id = created.json()["id"]
    duplicate = client.post("/cases", json={"career": career}, headers=est)
    assert duplicate.status_code == 409

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE expedientes.expedientes SET estado = 'DETENIDO' "
                "WHERE id = CAST(:id AS uuid)"
            ),
            {"id": case_id},
        )
    still_active = client.post("/cases", json={"career": career}, headers=est)
    assert still_active.status_code == 409

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE expedientes.expedientes SET estado = 'ENTREGADO' "
                "WHERE id = CAST(:id AS uuid)"
            ),
            {"id": case_id},
        )
    after_delivery = client.post("/cases", json={"career": career}, headers=est)
    assert after_delivery.status_code == 201, after_delivery.text

    rejected = client.post(
        "/cases", json={"career": unapproved_career}, headers=est
    )
    assert rejected.status_code == 422


def test_sedes_calendario_versionado_y_auditoria(db_engine, pg_client):
    client = pg_client
    _users(db_engine)
    _, uar = _login(client, "uar1")
    holiday = _future_weekday(12)
    next_day = _next_weekday(holiday + timedelta(days=1), {holiday})
    second_day = _next_weekday(next_day + timedelta(days=1), {holiday})
    anio = holiday.year

    site = client.post(
        "/sites",
        json={
            "nombre": "Sede Local",
            "provincia": "Pichincha",
            "canton": "Rumiñahui",
            "hora_apertura": "08:00:00",
            "hora_cierre": "12:00:00",
        },
        headers=uar,
    )
    assert site.status_code == 200, site.text
    assert site.json()["provincia"] == "Pichincha"
    version = client.post(
        "/calendar/versions",
        json={
            "anio": anio,
            "fuente": "Municipio de prueba",
            "feriados": [
                {
                    "fecha": holiday.isoformat(),
                    "tipo": "local",
                    "ambito": "provincia",
                    "provincia": "Pichincha",
                    "motivo": "Feriado provincial",
                    "fuente": "Municipio de prueba",
                }
            ],
        },
        headers=uar,
    )
    assert version.status_code == 201, version.text
    vid = version.json()["id"]
    assert (
        client.post(f"/calendar/versions/{vid}/publish", headers=uar).status_code == 200
    )
    # Segunda publicación es idempotente.
    assert (
        client.post(f"/calendar/versions/{vid}/publish", headers=uar)
        .json()["estado"]
        == "vigente"
    )

    base = {
        "id": "local-1",
        "site": "Sede Local",
        "starts_at": _local_slot(next_day, "08:00:00"),
        "duration_minutes": 60,
    }
    # Feriado local coincide por provincia y bloquea el cupo.
    assert (
        client.post(
            "/slots",
            json={**base, "id": "local-feriado", "starts_at": _local_slot(holiday, "08:00:00")},
            headers=uar,
        ).status_code
        == 422
    )
    # Horario particular de la sede: 07:30 queda fuera.
    assert (
        client.post(
            "/slots",
            json={**base, "id": "local-temprano", "starts_at": _local_slot(next_day, "07:30:00")},
            headers=uar,
        ).status_code
        == 422
    )
    assert client.post("/slots", json=base, headers=uar).status_code == 201
    # Cambiar el cierre a 08:30 dejaría el cupo 08:00-09:00 fuera de jornada.
    too_short = client.post(
        "/sites",
        json={
            "nombre": "Sede Local",
            "provincia": "Pichincha",
            "canton": "Rumiñahui",
            "hora_apertura": "08:00:00",
            "hora_cierre": "08:30:00",
        },
        headers=uar,
    )
    assert too_short.status_code == 409, too_short.text
    # Con cierre 09:30 el cupo sigue siendo válido.
    assert (
        client.post(
            "/sites",
            json={
                "nombre": "Sede Local",
                "provincia": "Pichincha",
                "canton": "Rumiñahui",
                "hora_apertura": "08:00:00",
                "hora_cierre": "09:30:00",
            },
            headers=uar,
        ).status_code
        == 200
    )
    closure = client.post(
        "/calendar/closures",
        json={
            "day": second_day.isoformat(),
            "site": "Sede Local",
            "reason": "Cierre de sede",
            "fuente": "Resolución interna",
        },
        headers=uar,
    )
    assert closure.status_code == 201
    assert closure.json()["fuente"] == "Resolución interna"
    assert (
        client.post(
            "/slots",
            json={**base, "id": "local-cerrado", "starts_at": _local_slot(second_day, "08:00:00")},
            headers=uar,
        ).status_code
        == 422
    )
    # Sitio inexistente en versión: 404; calendario inválido: 422/409.
    assert (
        client.post(
            "/calendar/versions/00000000-0000-0000-0000-000000000000/publish",
            headers=uar,
        ).status_code
        == 404
    )
    with Session(db_engine) as session:
        result = verify_audit_chain(session)
        assert result.valid is True
        tipos = {
            row[0]
            for row in session.execute(
                text("SELECT DISTINCT tipo FROM auditoria.eventos")
            ).all()
        }
    assert {
        "sede_configurada",
        "calendario_version_creada",
        "calendario_version_publicada",
        "cierre_calendario",
    } <= tipos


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
    set_cookie = response.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie and "Secure" in set_cookie
    # La cookie HttpOnly autentica sin cabeceras (el cliente de prueba usa HTTPS).
    me = client.get("/auth/me")
    assert me.status_code == 200 and me.json()["rol"] == "estudiante"
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )
    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me").status_code == 401
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )


def test_login_acepta_contrato_del_frontend(db_engine, pg_client):
    client = pg_client
    uid = _seed_user(db_engine, "front_user", "estudiante")
    response = client.post(
        "/auth/login", json={"username": "front_user", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # Campos que consume frontend/src/App.tsx + contrato backend preservado.
    assert body["role"] == "estudiante"
    assert body["user_id"] == uid
    assert body["username"] == "front_user"
    assert body["display_name"] == "front_user"
    assert body["access_token"] == body["token"]
    assert body["rol"] == "estudiante"
    assert body["usuario"] == "front_user"
    assert body["expires_in"] > 0
    me = client.get(
        "/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    )
    assert me.status_code == 200 and me.json() == {"id": uid, "rol": "estudiante"}


def test_auth_demo_deshabilitado_por_defecto_y_modo_explicito(db_engine, app_dsn):
    uid = _seed_user(db_engine, "demo_user", "uar")
    app = create_app(app_dsn)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/slots").status_code == 401
        assert client.get("/auth/login").status_code == 405
        # Cabeceras demo NO autentican por defecto en PostgreSQL.
        assert (
            client.get(
                "/slots", headers={"X-Demo-User": uid, "X-Demo-Role": "uar"}
            ).status_code
            == 401
        )
    app.state.backend.close()

    # Solo con opt-in explícito se aceptan cabeceras demo en PostgreSQL.
    demo_app = create_app(app_dsn, allow_demo_auth=True)
    with TestClient(demo_app, base_url="https://testserver") as client:
        ok = client.get(
            "/slots", headers={"X-Demo-User": uid, "X-Demo-Role": "uar"}
        )
        assert ok.status_code == 200
        assert (
            client.get(
                "/slots", headers={"X-Demo-User": uid, "X-Demo-Role": "director"}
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
    demo_app.state.backend.close()

    # create_app() sin URL ni modo demo falla cerrado; demo=True es explícito.
    with pytest.raises(RuntimeError):
        create_app()
    assert create_app(demo=True).state.backend.kind == "memory"


def test_multiple_roles_deterministic_and_cross_column_login(db_engine, pg_client):
    client = pg_client
    uid = _seed_user(db_engine, "multi_user", "estudiante")
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                "VALUES (CAST(:u AS uuid), 'uar')"
            ),
            {"u": uid},
        )
    response = client.post(
        "/auth/login", json={"usuario": "multi_user", "password": PASSWORD}
    )
    assert response.status_code == 200
    # Precedencia documentada: estudiante antes que uar.
    assert response.json()["rol"] == "estudiante"

    # usuario de A no es ambiguo con el correo de B.
    _seed_user(db_engine, "correo@example.com", "estudiante")
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE identidad.usuarios SET correo = 'alias@example.com' "
                 "WHERE usuario = 'correo@example.com'")
        )
    with db_engine.begin() as conn:
        other = conn.execute(
            text(
                "INSERT INTO identidad.usuarios "
                "(usuario, nombre_visible, correo, password_hash, activo) "
                "VALUES ('emailuser', 'emailuser', 'correo@example.com', :p, true) "
                "RETURNING id"
            ),
            {"p": hash_password("Otra-clave-2026")},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                "VALUES (:u, 'estudiante')"
            ),
            {"u": other},
        )
    # El identificador exacto 'correo@example.com' inicia sesión como A, no como B.
    assert (
        client.post(
            "/auth/login",
            json={"usuario": "correo@example.com", "password": "Otra-clave-2026"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login",
            json={"usuario": "correo@example.com", "password": PASSWORD},
        ).json()["usuario"]
        == "correo@example.com"
    )


def test_list_cases_enforces_role_isolation_in_postgres(db_engine, pg_client):
    client = pg_client
    _seed_user(db_engine, "list_est1", "estudiante")
    _seed_user(db_engine, "list_est2", "estudiante")
    dir1_id = _seed_user(db_engine, "list_dir1", "director")
    _seed_user(db_engine, "list_dir2", "director")
    _seed_user(db_engine, "list_uar", "uar")
    _seed_user(db_engine, "list_sen", "senescyt")

    _, est1 = _login(client, "list_est1")
    _, est2 = _login(client, "list_est2")
    _, dir1 = _login(client, "list_dir1")
    _, dir2 = _login(client, "list_dir2")
    _, uar = _login(client, "list_uar")
    _, sen = _login(client, "list_sen")

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre) "
                "VALUES ('Ingeniería en Software'), ('Ingeniería Civil')"
            )
        )
    assert client.put(
        "/careers/Ingenier%C3%ADa%20en%20Software/director",
        json={"director_id": dir1_id},
        headers=uar,
    ).status_code == 200
    c1 = client.post("/cases", json={"career": "Ingeniería en Software"}, headers=est1).json()["id"]
    c2 = client.post("/cases", json={"career": "Ingeniería Civil"}, headers=est2).json()["id"]

    r_est1 = client.get("/cases", headers=est1)
    assert r_est1.status_code == 200
    assert [item["id"] for item in r_est1.json()] == [c1]
    assert "student_username" not in r_est1.json()[0]

    r_dir1 = client.get("/cases", headers=dir1)
    assert r_dir1.status_code == 200
    assert [item["id"] for item in r_dir1.json()] == [c1]

    r_dir2 = client.get("/cases", headers=dir2)
    assert r_dir2.status_code == 200
    assert r_dir2.json() == []

    r_uar = client.get("/cases", headers=uar)
    assert r_uar.status_code == 200
    by_id = {item["id"]: item for item in r_uar.json()}
    assert {c1, c2}.issubset(by_id)
    assert by_id[c1]["student_username"] == "list_est1"
    assert by_id[c2]["student_username"] == "list_est2"

    assert client.get("/cases", headers=sen).status_code == 403


def test_csrf_double_submit_required_for_cookie_mutations(db_engine, pg_client):
    client = pg_client
    _seed_user(db_engine, "csrf_est", "estudiante")
    login = client.post("/auth/login", json={"usuario": "csrf_est", "password": PASSWORD})
    assert login.status_code == 200
    csrf_token = login.json()["csrf_token"]
    assert csrf_token and "csrf_token" not in login.cookies

    # GET con cookie funciona sin X-CSRF-Token; mutación sin CSRF es rechazada (403).
    assert client.get("/cases").status_code == 200
    assert client.post("/cases", json={"career": "Software"}).status_code == 403
    assert (
        client.post(
            "/cases",
            json={"career": "Software"},
            headers={"X-CSRF-Token": "invalido"},
        ).status_code
        == 403
    )
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre, ces_estado) "
                "VALUES ('Software', 'vigente')"
            )
        )
    assert (
        client.post(
            "/cases",
            json={"career": "Software"},
            headers={"X-CSRF-Token": csrf_token},
        ).status_code
        == 201
    )


def test_login_rate_limit_blocks_and_audits(db_engine, app_dsn):
    _seed_user(db_engine, "rl_user", "estudiante")
    limited_app = create_app(app_dsn, login_rate_limit=3, login_rate_window=60)
    try:
        with TestClient(limited_app, base_url="https://testserver") as client:
            for _ in range(3):
                assert (
                    client.post(
                        "/auth/login",
                        json={"usuario": "rl_user", "password": "wrong-password"},
                    ).status_code
                    == 401
                )
            blocked = client.post(
                "/auth/login",
                json={"usuario": "rl_user", "password": PASSWORD},
            )
            assert blocked.status_code == 429
            assert int(blocked.headers["retry-after"]) >= 1

        with db_engine.connect() as conn:
            count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM auditoria.eventos "
                    "WHERE tipo = 'login_bloqueado_rate_limit'"
                )
            ).scalar_one()
        assert count >= 1
    finally:
        limited_app.state.backend.close()


def test_provisional_copy_and_audit_verify_in_postgres(db_engine, pg_client):
    client = pg_client
    _seed_user(db_engine, "prov_est", "estudiante")
    dir_id = _seed_user(db_engine, "prov_dir", "director")
    _seed_user(db_engine, "prov_uar", "uar")
    _seed_user(db_engine, "prov_sen", "senescyt")

    _, est = _login(client, "prov_est")
    _, director = _login(client, "prov_dir")
    _, uar = _login(client, "prov_uar")
    _, sen = _login(client, "prov_sen")

    assert client.put(
        "/careers/Ingenier%C3%ADa%20Electr%C3%B3nica/director",
        json={"director_id": dir_id},
        headers=uar,
    ).status_code == 200
    cid = client.post("/cases", json={"career": "Ingeniería Electrónica"}, headers=est).json()["id"]
    prov = client.get(f"/cases/{cid}/provisional-copy", headers=est)
    assert prov.status_code == 409

    assert client.post(f"/cases/{cid}/review/curricular", json={"approved": True}, headers=director).status_code == 200
    assert client.get(f"/cases/{cid}/provisional-copy", headers=est).status_code == 409
    assert client.post(f"/cases/{cid}/review/uar", json={"approved": True}, headers=uar).status_code == 200
    prov = client.get(f"/cases/{cid}/provisional-copy", headers=est)
    assert prov.status_code == 200
    assert prov.headers["content-type"] == "application/pdf"
    assert "no-store" in prov.headers.get("cache-control", "")
    assert prov.content.startswith(b"%PDF-1.4")
    assert b"COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACION" in prov.content
    payload = "resolucion oficial pg"
    assert client.post(
        f"/cases/{cid}/documents",
        json={"kind": "resolucion", "content": payload, "expected_hash": sha256(payload.encode()).hexdigest()},
        headers=sen,
    ).status_code == 201
    assert client.get(f"/cases/{cid}/provisional-copy", headers=est).status_code == 410

    assert client.get("/audit/verify", headers=est).status_code == 403
    audit = client.get("/audit/verify", headers=uar)
    assert audit.status_code == 200
    assert audit.json()["valid"] is True
    assert audit.json()["total"] >= 4

def test_evidencia_bloquea_aprobaciones_incompletas(db_engine, pg_client):
    import json
    from app.modules.demo_academics import demo_evidence

    users = _users(db_engine)
    _, student = _login(pg_client, "est1")
    _, director = _login(pg_client, "dir1")
    _, uar = _login(pg_client, "uar1")
    career = "Ingeniería en Sistemas"
    _assign_career_director(pg_client, uar, career, users["director"])
    cid = pg_client.post("/cases", json={"career": career}, headers=student).json()["id"]
    url = f"/cases/{cid}"

    def set_evidence(username):
        evidence = demo_evidence(username, career)
        with db_engine.begin() as conn:
            conn.execute(text(
                "UPDATE expedientes.expedientes SET evidencia_revision = CAST(:e AS jsonb) "
                "WHERE id = CAST(:id AS uuid)"
            ), {"e": json.dumps(evidence), "id": cid})

    for username in ("estudiante2", "estudiante.sin-datos"):
        set_evidence(username)
        response = pg_client.post(url + "/review/curricular", json={"approved": True}, headers=director)
        assert response.status_code == 422, response.text
    set_evidence("estudiante.documentos")
    response = pg_client.post(url + "/review/curricular", json={"approved": True}, headers=director)
    assert response.status_code == 200, response.text
    response = pg_client.post(url + "/review/uar", json={
        "approved": True, "checked_documents": ["identidad", "historial", "acta"],
    }, headers=uar)
    assert response.status_code == 422, response.text
    set_evidence("estudiante1")
    response = pg_client.post(url + "/review/uar", json={
        "approved": True, "checked_documents": ["identidad", "historial"],
    }, headers=uar)
    assert response.status_code == 422, response.text
    response = pg_client.post(url + "/review/uar", json={
        "approved": True, "checked_documents": ["identidad", "historial", "acta"],
    }, headers=uar)
    assert response.status_code == 200, response.text


def test_reingreso_demo_resuelve_lo_observado(db_engine, pg_client):
    """Con datos demo, reenviar deja la evidencia sin pendientes y la revisión puede aprobarse."""
    import json
    from app.modules.demo_academics import demo_evidence

    users = _users(db_engine)
    _, student = _login(pg_client, "est1")
    _, director = _login(pg_client, "dir1")
    _, uar = _login(pg_client, "uar1")
    career = "Ingeniería en Sistemas"
    _assign_career_director(pg_client, uar, career, users["director"])
    cid = pg_client.post("/cases", json={"career": career}, headers=student).json()["id"]
    url = f"/cases/{cid}"
    with db_engine.begin() as conn:
        conn.execute(text(
            "UPDATE expedientes.expedientes SET evidencia_revision = CAST(:e AS jsonb) "
            "WHERE id = CAST(:id AS uuid)"
        ), {"e": json.dumps(demo_evidence("estudiante2", career)), "id": cid})

    observed = pg_client.post(url + "/review/curricular", json={"approved": False, "reason": "Falta Redes"}, headers=director)
    assert observed.status_code == 200, observed.text
    # Sin datos demo, el reingreso no toca la evidencia.
    assert pg_client.post(url + "/resubmit", json={"note": "Ya aprobé"}, headers=student).status_code == 200
    assert pg_client.get(url, headers=director).json()["review_evidence"]["academic_status"] == "pendiente"
    assert pg_client.post(url + "/review/curricular", json={"approved": False, "reason": "Sigue Redes"}, headers=director).status_code == 200

    pg_client.app.state.backend.demo_academic_data = True
    assert pg_client.post(url + "/resubmit", json={"note": "Ahora sí"}, headers=student).status_code == 200
    assert pg_client.get(url, headers=director).json()["review_evidence"]["academic_status"] == "cumple"
    approved = pg_client.post(url + "/review/curricular", json={"approved": True}, headers=director)
    assert approved.status_code == 200, approved.text
    with db_engine.connect() as conn:
        datos = conn.execute(text(
            "SELECT datos FROM auditoria.eventos WHERE expediente_id = CAST(:id AS uuid) "
            "AND tipo = 'reingreso' ORDER BY seq DESC LIMIT 1"
        ), {"id": cid}).scalar_one()
    assert datos["evidencia_demo_actualizada"] is True

