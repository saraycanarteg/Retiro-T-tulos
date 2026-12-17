"""Pruebas en vivo de privilegios de espe_app (tarea C2)."""
import psycopg
import pytest
from psycopg import errors
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.roles import APP_ROLE, MIGRADOR_ROLE, to_psycopg_dsn, verify_app_role
from app.modules.auditoria.service import append_event


def test_espe_app_no_puede_ddl_ni_mutar_auditoria(provisioned_roles):
    result = verify_app_role(provisioned_roles["app_dsn"])
    assert result["ok"] is True, result


def test_espe_app_puede_operar_expedientes_pero_no_borrarlos(
    provisioned_roles, db_engine
):
    with db_engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios (usuario, nombre_visible) "
                "VALUES ('app_test', 'app_test') RETURNING id"
            )
        ).scalar_one()
    with psycopg.connect(
        to_psycopg_dsn(provisioned_roles["app_dsn"])
    ) as conn:
        cid = conn.execute(
            "INSERT INTO expedientes.carreras (nombre) "
            "VALUES ('Carrera app') RETURNING id"
        ).fetchone()[0]
        case_id = conn.execute(
            "INSERT INTO expedientes.expedientes (estudiante_id, carrera_id) "
            "VALUES (%s, %s) RETURNING id",
            (uid, cid),
        ).fetchone()[0]
        assert case_id is not None
        count = conn.execute("SELECT count(*) FROM expedientes.expedientes").fetchone()[0]
        assert count == 1
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("DELETE FROM expedientes.expedientes WHERE id = %s", (case_id,))
        conn.rollback()

        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(
                "UPDATE expedientes.documentos SET sha256 = sha256 WHERE false"
            )
        conn.rollback()
        conn.execute(
            "UPDATE expedientes.documentos "
            "SET estado_verificacion = estado_verificacion WHERE false"
        )
        conn.rollback()

        # No puede modificar usuarios, insertar roles ni crear tablas temporales.
        for statement in (
            "UPDATE identidad.usuarios SET activo = false WHERE id = %s",
            "INSERT INTO identidad.roles_asignados (usuario_id, rol) VALUES (%s, 'uar')",
            "CREATE TEMP TABLE _permiso_temp (id integer)",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                params = (uid,) if "%s" in statement else None
                conn.execute(statement, params)
            conn.rollback()


def test_espe_app_puede_anexar_eventos_de_auditoria(provisioned_roles, db_engine):
    # El servicio de auditoría funciona también con el rol de mínimo privilegio:
    # solo SELECT/INSERT sobre auditoria.eventos + uso de la secuencia.
    from sqlalchemy import create_engine

    with db_engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios (usuario, nombre_visible) "
                "VALUES ('aud_app', 'aud_app') RETURNING id"
            )
        ).scalar_one()
        career = conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre) "
                "VALUES ('Carrera aud') RETURNING id"
            )
        ).scalar_one()
        case_id = conn.execute(
            text(
                "INSERT INTO expedientes.expedientes (estudiante_id, carrera_id) "
                "VALUES (:u, :c) RETURNING id"
            ),
            {"u": uid, "c": career},
        ).scalar_one()

    engine = create_engine(provisioned_roles["app_dsn"], future=True)
    with Session(engine) as session:
        append_event(
            session,
            tipo="solicitud",
            actor_id=str(uid),
            actor_rol="estudiante",
            expediente_id=str(case_id),
            datos={"origen": "app_role"},
        )
        session.commit()
    engine.dispose()


def test_roles_tienen_atributos_de_minimo_privilegio(provisioned_roles):
    with psycopg.connect(
        to_psycopg_dsn(provisioned_roles["admin_url"]), autocommit=True
    ) as conn:
        rows = conn.execute(
            "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolcanlogin "
            "FROM pg_roles WHERE rolname = ANY(%s)",
            ([APP_ROLE, MIGRADOR_ROLE],),
        ).fetchall()
    by_name = {row[0]: row[1:] for row in rows}
    assert set(by_name) == {APP_ROLE, MIGRADOR_ROLE}
    for role in (APP_ROLE, MIGRADOR_ROLE):
        rolsuper, createdb, createrole, bypassrls, canlogin = by_name[role]
        assert rolsuper is False
        assert createdb is False
        assert createrole is False
        assert bypassrls is False
        assert canlogin is True
