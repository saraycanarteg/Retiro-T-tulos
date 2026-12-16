"""Simulacro de respaldo y restauración aislada con datos sintéticos (C4)."""
import os
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.backup import run_restore_drill, snapshot_database
from app.db.roles import to_psycopg_dsn
from app.modules.agenda.calendario import (
    crear_version_calendario,
    feriados_nacionales_2027,
    publicar_version_calendario,
)
from app.modules.agenda.reservas import crear_cupo, reservar_cupo
from app.modules.auditoria.service import append_event
from app.modules.identidad.sessions import create_session

PASSPHRASE = "frase-de-respaldo-segura-2026"
TARGET_DB = f"retiro_restore_drill_test_{uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def clean_db(db_engine):
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE auditoria.eventos, expedientes.entregas, "
                "agenda.reagendamientos, agenda.citas, agenda.feriados, "
                "agenda.calendario_versiones, agenda.cierres, agenda.cupos, "
                "agenda.sedes, expedientes.revisiones, expedientes.documentos, "
                "expedientes.perfiles_criptograficos, "
                "identidad.sesiones, identidad.roles_asignados, "
                "expedientes.expedientes, expedientes.carreras, identidad.usuarios "
                "RESTART IDENTITY CASCADE"
            )
        )
    return db_engine


def _seed(engine) -> dict:
    with engine.begin() as conn:
        def user(username, role):
            uid = conn.execute(
                text(
                    "INSERT INTO identidad.usuarios (usuario, nombre_visible) "
                    "VALUES (:u, :u) RETURNING id"
                ),
                {"u": username},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                    "VALUES (:u, :r)"
                ),
                {"u": uid, "r": role},
            )
            return str(uid)

        students = [user("est1", "estudiante"), user("est2", "estudiante")]
        director = user("dir1", "director")
        uar = user("uar1", "uar")
        senescyt = user("senescyt1", "senescyt")
        careers = [
            str(
                conn.execute(
                    text(
                        "INSERT INTO expedientes.carreras (nombre) VALUES (:n) RETURNING id"
                    ),
                    {"n": nombre},
                ).scalar_one()
            )
            for nombre in ("Ingeniería de Software", "Automatización")
        ]
        cases = []
        for student, career in zip(students, careers):
            cases.append(
                str(
                    conn.execute(
                        text(
                            "INSERT INTO expedientes.expedientes "
                            "(estudiante_id, carrera_id, estado) "
                            "VALUES (CAST(:s AS uuid), CAST(:c AS uuid), 'LISTO_PARA_RETIRO') "
                            "RETURNING id"
                        ),
                        {"s": student, "c": career},
                    ).scalar_one()
                )
            )
        conn.execute(
            text(
                "INSERT INTO expedientes.revisiones "
                "(expediente_id, etapa, actor_id, aprobado, motivo) "
                "VALUES (CAST(:e AS uuid), 'curricular', CAST(:a AS uuid), true, '')"
            ),
            {"e": cases[0], "a": director},
        )
        conn.execute(
            text(
                "INSERT INTO expedientes.documentos "
                "(expediente_id, tipo, version, sha256, emisor_rol, emisor_id, nombre_archivo) "
                "VALUES (CAST(:e AS uuid), 'acta', 1, :h, 'uar', :i, 'acta.pdf')"
            ),
            {"e": cases[0], "h": "a" * 64, "i": uar},
        )
        sede = str(
            conn.execute(
                text(
                    "INSERT INTO agenda.sedes (nombre, provincia, canton) "
                    "VALUES ('Matriz', 'Pichincha', 'Rumiñahui') RETURNING id"
                )
            ).scalar_one()
        )
    return {
        "students": students,
        "director": director,
        "uar": uar,
        "senescyt": senescyt,
        "careers": careers,
        "cases": cases,
        "sede": sede,
    }


def _seed_dynamic(engine, data):
    with Session(engine) as session:
        version = crear_version_calendario(
            session,
            anio=2027,
            fuente="Calendario de prueba C4",
            feriados=feriados_nacionales_2027(),
            creado_por=data["uar"],
        )
        publicar_version_calendario(session, version_id=version, publicado_por=data["uar"])
        for cupo_id, dia in (("s1", date(2027, 1, 4)), ("s2", date(2027, 1, 5))):
            crear_cupo(
                session,
                cupo_id=cupo_id,
                sede_id=data["sede"],
                inicia_en=datetime.fromisoformat(f"{dia.isoformat()}T10:00:00-05:00"),
                creado_por=data["uar"],
            )
        session.commit()

        ahora = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
        reservar_cupo(
            session,
            expediente_id=data["cases"][0],
            cupo_id="s1",
            actor_id=data["students"][0],
            ahora=ahora,
        )
        session.commit()
        reservar_cupo(
            session,
            expediente_id=data["cases"][0],
            cupo_id="s2",
            actor_id=data["students"][0],
            motivo="Cambio de fecha",
            ahora=ahora,
        )
        session.commit()

        token, _ = create_session(session, data["students"][0], now=ahora)
        assert token
        append_event(
            session,
            tipo="solicitud",
            actor_id=data["students"][0],
            actor_rol="estudiante",
            expediente_id=data["cases"][0],
            datos={"carrera": "Ingeniería de Software"},
            ocurrido_en=ahora,
        )
        append_event(
            session,
            tipo="revision_curricular",
            actor_id=data["director"],
            actor_rol="director",
            expediente_id=data["cases"][0],
            datos={"aprobado": True},
            ocurrido_en=ahora + timedelta(minutes=1),
        )
        append_event(
            session,
            tipo="cita",
            actor_id=data["students"][0],
            actor_rol="estudiante",
            expediente_id=data["cases"][0],
            datos={"cupo": "s2"},
            ocurrido_en=ahora + timedelta(minutes=2),
        )
        session.commit()


def test_simulacro_respaldo_cifrado_restauracion_y_comparacion(db_engine, tmp_path):
    admin_url = os.environ["TEST_DATABASE_URL"]
    data = _seed(db_engine)
    _seed_dynamic(db_engine, data)

    before = snapshot_database(db_engine)
    assert before["total_rows"] >= 15

    result = run_restore_drill(
        admin_url,
        PASSPHRASE,
        target_db_name=TARGET_DB,
        admin_url=admin_url,
        workdir=tmp_path,
    )

    assert result["ok"] is True, result
    assert result["comparison"]["equal"] is True
    assert result["comparison"]["differences"] == []
    assert result["comparison"]["tables_compared"] == before["table_count"]
    assert result["source"]["table_count"] == before["table_count"]
    assert result["source"]["total_rows"] == before["total_rows"]
    assert result["audit_chain"] == {
        "valid": True,
        "total": 3,
        "broken_seq": None,
        "reason": None,
    }
    assert result["backup"]["encrypted_bytes"] > 0
    assert len(result["backup"]["ciphertext_sha256"]) == 64
    assert len(result["backup"]["plaintext_sha256"]) == 64
    assert result["target_db"] == TARGET_DB

    # La base aislada se eliminó al terminar el simulacro.
    with psycopg.connect(to_psycopg_dsn(admin_url), autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TARGET_DB,)
        ).fetchone()
    assert exists is None
    # El directorio temporal se limpió.
    assert list(tmp_path.iterdir()) == []


def test_simulacro_conserva_artefactos_si_se_solicita(db_engine, tmp_path):
    admin_url = os.environ["TEST_DATABASE_URL"]
    data = _seed(db_engine)
    _seed_dynamic(db_engine, data)
    result = run_restore_drill(
        admin_url,
        PASSPHRASE,
        target_db_name=TARGET_DB,
        admin_url=admin_url,
        workdir=tmp_path,
        keep_artifacts=True,
    )
    assert result["ok"] is True
    backup_file = os.path.join(result["artifacts_dir"], "source.dump.rtb")
    assert os.path.isfile(backup_file)
    assert open(backup_file, "rb").read(4) == b"RTB1"
    # No debe quedar el volcado en claro.
    assert not os.path.exists(os.path.join(result["artifacts_dir"], "source.dump"))
    assert not os.path.exists(os.path.join(result["artifacts_dir"], "restore.dump"))
