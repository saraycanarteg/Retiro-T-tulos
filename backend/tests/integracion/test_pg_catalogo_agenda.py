"""Catálogo CES, solicitudes duplicadas, etapa detenida y cancelación de turnos (PostgreSQL)."""
import secrets
from urllib.parse import quote

from sqlalchemy import text

from app.modules.identidad.passwords import hash_password

# Contraseña aleatoria por ejecución: no hay credenciales literales en el repositorio.
PASSWORD = secrets.token_urlsafe(18)
# Lunes hábil de 2027 (año con respaldo nacional de feriados).
DIA = "2027-01-04"


def _seed_user(engine, username, rol):
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios (usuario, nombre_visible, password_hash) "
                "VALUES (:u, :u, :p) RETURNING id"
            ),
            {"u": username, "p": hash_password(PASSWORD)},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO identidad.roles_asignados (usuario_id, rol) VALUES (:u, :r)"),
            {"u": uid, "r": rol},
        )
    return str(uid)


def _login(client, username):
    response = client.post("/auth/login", json={"usuario": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _actors(engine, client):
    ids = {
        "est": _seed_user(engine, "cat_est", "estudiante"),
        "est2": _seed_user(engine, "cat_est2", "estudiante"),
        "dir": _seed_user(engine, "cat_dir", "director"),
        "uar": _seed_user(engine, "cat_uar", "uar"),
        "sen": _seed_user(engine, "cat_sen", "senescyt"),
    }
    headers = {
        "est": _login(client, "cat_est"),
        "est2": _login(client, "cat_est2"),
        "dir": _login(client, "cat_dir"),
        "uar": _login(client, "cat_uar"),
        "sen": _login(client, "cat_sen"),
    }
    return ids, headers


def _career(client, uar, name, ces_estado="vigente"):
    response = client.put(
        f"/careers/{quote(name, safe='')}", json={"ces_estado": ces_estado}, headers=uar
    )
    assert response.status_code == 200, response.text
    return response.json()


def _set_state(engine, case_id, estado):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE expedientes.expedientes SET estado = :s WHERE id = CAST(:id AS uuid)"),
            {"s": estado, "id": case_id},
        )


def _shift_slot(engine, slot_id, delta):
    """Mueve un cupo en el tiempo; `delta` es un literal fijo del propio test."""
    queries = {
        "- interval '364 days'": "UPDATE agenda.cupos SET inicia_en = inicia_en - interval '364 days' WHERE id = :id",
        "+ interval '364 days'": "UPDATE agenda.cupos SET inicia_en = inicia_en + interval '364 days' WHERE id = :id",
    }
    with engine.begin() as conn:
        conn.execute(text(queries[delta]), {"id": slot_id})


def test_catalogo_ces_y_solicitudes_duplicadas(db_engine, pg_client):
    client = pg_client
    ids, h = _actors(db_engine, client)

    assert client.put("/careers/X", json={"ces_estado": "vigente"}, headers=h["est"]).status_code == 403
    assert client.get("/careers", headers=h["sen"]).status_code == 403
    _career(client, h["uar"], "Ingeniería Mecatrónica")
    _career(client, h["uar"], "Ingeniería en Sistemas e Informática", "no_vigente_habilitado")
    cerrada = _career(client, h["uar"], "Carrera cerrada", "no_vigente")
    assert cerrada["eligible"] is False

    # El estudiante solo ve las carreras que admiten solicitudes.
    student_view = client.get("/careers", headers=h["est"]).json()
    assert {c["name"] for c in student_view} == {
        "Ingeniería Mecatrónica", "Ingeniería en Sistemas e Informática",
    }
    uar_view = {c["name"]: c for c in client.get("/careers", headers=h["uar"]).json()}
    assert uar_view["Carrera cerrada"]["eligible"] is False

    assert client.post("/cases", json={"career": "Inexistente"}, headers=h["est"]).status_code == 422
    assert client.post("/cases", json={"career": "Carrera cerrada"}, headers=h["est"]).status_code == 422

    first = client.post("/cases", json={"career": "Ingeniería Mecatrónica"}, headers=h["est"])
    assert first.status_code == 201, first.text
    duplicate = client.post("/cases", json={"career": "Ingeniería Mecatrónica"}, headers=h["est"])
    assert duplicate.status_code == 409
    assert "solicitud activa" in duplicate.json()["detail"]
    # Otro estudiante u otra carrera habilitada no se bloquean.
    assert client.post("/cases", json={"career": "Ingeniería Mecatrónica"}, headers=h["est2"]).status_code == 201
    assert client.post(
        "/cases", json={"career": "Ingeniería en Sistemas e Informática"}, headers=h["est"]
    ).status_code == 201

    # Tras la entrega, el trámite deja de estar activo.
    _set_state(db_engine, first.json()["id"], "ENTREGADO")
    assert client.post("/cases", json={"career": "Ingeniería Mecatrónica"}, headers=h["est"]).status_code == 201

    assert client.get("/directors", headers=h["est"]).status_code == 403
    directors = client.get("/directors", headers=h["uar"]).json()
    assert {"id": ids["dir"], "username": "cat_dir", "display_name": "cat_dir"} in directors


def test_etapa_detenida_y_nota_de_reingreso(db_engine, pg_client):
    client = pg_client
    ids, h = _actors(db_engine, client)
    career = "Ingeniería Mecatrónica"
    assert client.put(
        f"/careers/{quote(career, safe='')}/director", json={"director_id": ids["dir"]}, headers=h["uar"]
    ).status_code == 200
    cid = client.post("/cases", json={"career": career}, headers=h["est"]).json()["id"]

    rejected = client.post(
        f"/cases/{cid}/review/curricular",
        json={"approved": False, "reason": "Falta aprobar Control"},
        headers=h["dir"],
    )
    assert rejected.status_code == 200, rejected.text
    own = client.get(f"/cases/{cid}", headers=h["est"]).json()
    assert own["state"] == "DETENIDO" and own["detained_stage"] == "curricular"
    assert client.get("/cases", headers=h["est"]).json()[0]["detained_stage"] == "curricular"

    resubmitted = client.post(
        f"/cases/{cid}/resubmit", json={"note": "Aprobé Control en el periodo extraordinario"},
        headers=h["est"],
    )
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["state"] == "SOLICITADO"
    assert resubmitted.json()["detained_stage"] is None
    history = client.get(f"/cases/{cid}", headers=h["uar"]).json()["history"]
    reingreso = [item for item in history if item["action"] == "reingreso"][-1]
    assert reingreso["nota"] == "Aprobé Control en el periodo extraordinario"
    # El director ve que es un reingreso, con la nota y el motivo anterior.
    pending = client.get(f"/cases/{cid}", headers=h["dir"]).json()["resubmission"]
    assert pending["stage"] == "curricular"
    assert pending["note"] == "Aprobé Control en el periodo extraordinario"
    assert pending["previous_reason"] == "Falta aprobar Control"
    listed = client.get("/cases", headers=h["dir"]).json()[0]
    assert listed["resubmission"]["note"] == pending["note"]
    assert "resubmission" not in client.get(f"/cases/{cid}", headers=h["est"]).json()

    # Un rechazo de UAR se informa como etapa 'uar'; el reingreso sin nota sigue siendo válido.
    assert client.post(f"/cases/{cid}/review/curricular", json={"approved": True}, headers=h["dir"]).status_code == 200
    assert client.post(
        f"/cases/{cid}/review/uar", json={"approved": False, "reason": "Acta ilegible"}, headers=h["uar"]
    ).status_code == 200
    assert client.get(f"/cases/{cid}", headers=h["est"]).json()["detained_stage"] == "uar"
    assert client.post(f"/cases/{cid}/resubmit", headers=h["est"]).status_code == 200
    assert client.get(f"/cases/{cid}", headers=h["est"]).json()["state"] == "CURRICULO_APROBADO"
    uar_pending = client.get(f"/cases/{cid}", headers=h["uar"]).json()["resubmission"]
    assert uar_pending == {**uar_pending, "stage": "uar", "note": "", "previous_reason": "Acta ilegible"}
    # Ese reingreso vuelve a la UAR: el director ya no lo ve como pendiente suyo.
    assert "resubmission" not in client.get(f"/cases/{cid}", headers=h["dir"]).json()


def test_cancelacion_de_turno_y_cierre_con_citas(db_engine, pg_client):
    client = pg_client
    ids, h = _actors(db_engine, client)
    _career(client, h["uar"], "Biotecnología")
    cid = client.post("/cases", json={"career": "Biotecnología"}, headers=h["est"]).json()["id"]
    _set_state(db_engine, cid, "LISTO_PARA_RETIRO")
    for slot_id, hour in (("t1", "09:00:00"), ("t2", "11:00:00")):
        slot = {"id": slot_id, "site": "Matriz", "starts_at": f"{DIA}T{hour}-05:00"}
        assert client.post("/slots", json=slot, headers=h["uar"]).status_code == 201

    assert client.post(f"/cases/{cid}/appointment", json={"slot_id": "t1"}, headers=h["est"]).status_code == 200
    cancel = {"reason": "Tengo un examen ese día"}
    assert client.post(f"/cases/{cid}/appointment/cancel", json={"reason": ""}, headers=h["est"]).status_code == 422
    assert client.post(
        f"/cases/{cid}/appointment/cancel", json={**cancel, "no_show": True}, headers=h["est"]
    ).status_code == 403
    assert client.post(
        f"/cases/{cid}/appointment/cancel", json={**cancel, "no_show": True}, headers=h["uar"]
    ).status_code == 409  # el turno todavía no ocurre
    assert client.post(f"/cases/{cid}/appointment/cancel", json=cancel, headers=h["est2"]).status_code == 404

    cancelled = client.post(f"/cases/{cid}/appointment/cancel", json=cancel, headers=h["est"])
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "LISTO_PARA_RETIRO"
    assert cancelled.json()["appointment"] is None
    assert cancelled.json()["last_cancellation"]["kind"] == "estudiante"
    assert cancelled.json()["last_cancellation"]["reason"] == "Tengo un examen ese día"
    assert "t1" in {s["id"] for s in client.get("/slots", headers=h["est"]).json()}
    assert client.post(f"/cases/{cid}/appointment/cancel", json=cancel, headers=h["est"]).status_code == 409

    # Un cierre posterior cancela la cita de ese día y avisa al estudiante.
    assert client.post(f"/cases/{cid}/appointment", json={"slot_id": "t2"}, headers=h["est"]).status_code == 200
    # Con el turno ya iniciado, el estudiante recibe un mensaje dirigido a él.
    _shift_slot(db_engine, "t2", "- interval '364 days'")
    late = client.post(f"/cases/{cid}/appointment/cancel", json=cancel, headers=h["est"])
    assert late.status_code == 409 and "la UAR registrará la inasistencia" in late.json()["detail"]
    _shift_slot(db_engine, "t2", "+ interval '364 days'")

    # La vista previa cuenta los turnos sin cancelarlos y detecta una sede inexistente.
    target = {"day": DIA, "site": "Matriz"}
    preview = client.post("/calendar/closures/preview", json=target, headers=h["uar"])
    assert preview.status_code == 200, preview.text
    assert preview.json() == {**target, "known_site": True, "appointments": 1}
    assert client.get(f"/cases/{cid}", headers=h["est"]).json()["state"] == "TURNO_AGENDADO"
    typo = client.post("/calendar/closures/preview", json={**target, "site": "Matrix"}, headers=h["uar"])
    assert typo.json()["known_site"] is False
    assert client.post("/calendar/closures/preview", json=target, headers=h["est"]).status_code == 403
    closure = client.post(
        "/calendar/closures",
        json={"day": DIA, "site": "Matriz", "reason": "Mantenimiento eléctrico"},
        headers=h["uar"],
    )
    assert closure.status_code == 201, closure.text
    assert closure.json()["cancelled_appointments"] == [{"case_id": cid, "slot_id": "t2"}]
    case = client.get(f"/cases/{cid}", headers=h["uar"]).json()
    assert case["state"] == "LISTO_PARA_RETIRO" and case["appointment"] is None
    actions = [item["action"] for item in case["history"]]
    assert actions[-2:] == ["cita_cancelada", "aviso_simulado"]
    notice = client.get(f"/cases/{cid}", headers=h["est"]).json()["last_cancellation"]
    assert notice["kind"] == "cierre" and notice["reason"] == "Cierre de sede: Mantenimiento eléctrico"
    assert client.get("/slots", headers=h["est"]).json() == []

    closures = client.get("/calendar/closures", headers=h["uar"]).json()
    assert {"day": DIA, "site": "Matriz", "reason": "Mantenimiento eléctrico", "fuente": "manual"} in closures
    assert client.get("/calendar/closures", headers=h["est"]).status_code == 403
    assert [s["nombre"] for s in client.get("/sites", headers=h["uar"]).json()] == ["Matriz"]
    assert client.get("/calendar/versions", headers=h["uar"]).json() == []


def test_sin_calendario_del_anio_no_se_publican_cupos(db_engine, pg_client):
    client = pg_client
    _, h = _actors(db_engine, client)
    response = client.post(
        "/slots",
        json={"id": "sin-calendario", "site": "Matriz", "starts_at": "2029-05-28T10:00:00-05:00"},
        headers=h["uar"],
    )
    assert response.status_code == 422
    assert "No hay calendario de feriados vigente para 2029" in response.json()["detail"]
