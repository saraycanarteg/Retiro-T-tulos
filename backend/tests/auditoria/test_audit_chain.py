"""Pruebas de la bitácora hash-encadenada (tarea C2)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.auditoria.service import (
    GENESIS_HASH,
    append_event,
    canonical_json,
    compute_event_hash,
    verify_audit_chain,
)


def _user_and_case(engine, username="est-1", career="Ingeniería de Software"):
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios (usuario, nombre_visible) "
                "VALUES (:u, :u) RETURNING id"
            ),
            {"u": username},
        ).scalar_one()
        cid = conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre) VALUES (:n) RETURNING id"
            ),
            {"n": career},
        ).scalar_one()
        case_id = conn.execute(
            text(
                "INSERT INTO expedientes.expedientes (estudiante_id, carrera_id) "
                "VALUES (:u, :c) RETURNING id"
            ),
            {"u": uid, "c": cid},
        ).scalar_one()
    return str(uid), str(case_id)


def test_cadena_valida_registra_actor_y_enlaza_hashes(db_engine):
    uid, case_id = _user_and_case(db_engine)
    t0 = datetime(2026, 12, 15, 15, 0, 0, tzinfo=timezone.utc)

    with Session(db_engine) as session:
        e1 = append_event(
            session,
            tipo="solicitud",
            actor_id=uid,
            actor_rol="estudiante",
            expediente_id=case_id,
            datos={"carrera": "Ingeniería de Software"},
            ocurrido_en=t0,
        )
        e2 = append_event(
            session,
            tipo="revision_curricular",
            actor_id="dir-1",
            actor_rol="director",
            expediente_id=case_id,
            datos={"aprobado": True},
            ocurrido_en=t0 + timedelta(seconds=5),
        )
        session.commit()

        assert e1["seq"] == 1
        assert e1["prev_hash"] == GENESIS_HASH
        assert e2["seq"] == 2
        assert e2["prev_hash"] == e1["event_hash"]
        assert e2["actor_id"] == "dir-1"
        assert e2["actor_rol"] == "director"

        result = verify_audit_chain(session)
        assert result.valid is True
        assert result.total == 2
        assert result.broken_seq is None


def test_alteracion_de_fila_se_detecta_en_su_seq(db_engine):
    _, case_id = _user_and_case(db_engine)
    with Session(db_engine) as session:
        append_event(
            session,
            tipo="solicitud",
            actor_id="est-1",
            actor_rol="estudiante",
            expediente_id=case_id,
            datos={"carrera": "Sistemas"},
        )
        append_event(
            session,
            tipo="revision_curricular",
            actor_id="dir-1",
            actor_rol="director",
            expediente_id=case_id,
            datos={"aprobado": True},
        )
        session.commit()
        assert verify_audit_chain(session).valid is True

    # Simula a un DBA/atacante con privilegios de dueño que altera el payload.
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE auditoria.eventos SET datos = '{\"aprobado\": false}'::jsonb "
                "WHERE seq = 2"
            )
        )

    with Session(db_engine) as session:
        result = verify_audit_chain(session)
        assert result.valid is False
        assert result.broken_seq == 2
        assert result.total == 2


def test_borrado_de_evento_intermedio_rompe_el_enlace(db_engine):
    _, case_id = _user_and_case(db_engine)
    with Session(db_engine) as session:
        for i in range(3):
            append_event(
                session,
                tipo=f"evento_{i + 1}",
                actor_id="uar-1",
                actor_rol="uar",
                expediente_id=case_id,
                datos={"i": i + 1},
                ocurrido_en=datetime(2026, 12, 15, 15, i, tzinfo=timezone.utc),
            )
        session.commit()

    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM auditoria.eventos WHERE seq = 2"))

    with Session(db_engine) as session:
        result = verify_audit_chain(session)
        assert result.valid is False
        # El siguiente evento conserva seq=3 pero su prev_hash apunta al borrado.
        assert result.broken_seq == 3


def test_actor_rol_invalido_y_fechas_sin_zona_se_rechazan(db_engine):
    _, case_id = _user_and_case(db_engine)
    with Session(db_engine) as session:
        with pytest.raises(ValueError):
            append_event(
                session,
                tipo="x",
                actor_id="x",
                actor_rol="superadmin",
                expediente_id=case_id,
            )
        with pytest.raises(ValueError):
            append_event(
                session,
                tipo="x",
                actor_id="x",
                actor_rol="estudiante",
                expediente_id=case_id,
                ocurrido_en=datetime(2026, 12, 15, 12, 0),
            )
        with pytest.raises((TypeError, ValueError)):
            append_event(
                session,
                tipo="x",
                actor_id="x",
                actor_rol="estudiante",
                expediente_id=case_id,
                datos={"no_json": {1, 2}},
            )


def test_uuid_mayusculas_o_compactas_se_canonicalizan(db_engine):
    uid, case_id = _user_and_case(db_engine)
    upper = case_id.upper()
    compact = case_id.replace("-", "")
    with Session(db_engine) as session:
        event = append_event(
            session,
            tipo="solicitud",
            actor_id=uid,
            actor_rol="estudiante",
            expediente_id=upper,
            correlacion_id=compact,
            datos={"ok": True},
        )
        session.commit()
        assert event["expediente_id"] == case_id
        assert event["correlacion_id"] == case_id
        result = verify_audit_chain(session)
        assert result.valid is True
        assert result.broken_seq is None
        with pytest.raises(ValueError):
            append_event(
                session,
                tipo="x",
                actor_id=uid,
                actor_rol="estudiante",
                expediente_id="no-es-uuid",
            )


def test_formula_de_hash_es_reproducible():
    body = {
        "seq": 1,
        "event_id": "00000000-0000-0000-0000-000000000001",
        "expediente_id": None,
        "tipo": "solicitud",
        "actor_id": "est-1",
        "actor_rol": "estudiante",
        "correlacion_id": None,
        "datos": {"b": 2, "a": 1},
        "ocurrido_en": "2026-12-15T15:00:00.000000Z",
        "prev_hash": GENESIS_HASH,
    }
    canonical = canonical_json(body)
    # Claves ordenadas y sin espacios; mismo resultado si se permuta el dict.
    assert canonical == (
        '{"actor_id":"est-1","actor_rol":"estudiante","correlacion_id":null,'
        '"datos":{"a":1,"b":2},"event_id":"00000000-0000-0000-0000-000000000001",'
        '"expediente_id":null,"ocurrido_en":"2026-12-15T15:00:00.000000Z",'
        '"prev_hash":"' + GENESIS_HASH + '","seq":1,"tipo":"solicitud"}'
    )
    assert compute_event_hash(body, GENESIS_HASH) == compute_event_hash(
        dict(reversed(list(body.items()))), GENESIS_HASH
    )


def test_append_concurrente_mantiene_una_sola_cadena(db_engine):
    _, case_id = _user_and_case(db_engine)
    total = 12

    def add(i: int) -> None:
        with Session(db_engine) as session:
            append_event(
                session,
                tipo="evento_concurrente",
                actor_id=f"actor-{i % 3}",
                actor_rol="uar",
                expediente_id=case_id,
                datos={"i": i},
                ocurrido_en=datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)
                + timedelta(milliseconds=i),
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(add, range(total)))

    with Session(db_engine) as session:
        result = verify_audit_chain(session)
        assert result.valid is True
        assert result.total == total
