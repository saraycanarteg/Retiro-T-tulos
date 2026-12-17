"""Aprovisionamiento de roles PostgreSQL de mínimo privilegio (C2).

Uso típico (dueño/superusuario):
    DATABASE_ADMIN_URL=postgresql+psycopg://...
    ESPE_APP_PASSWORD=...
    ESPE_MIGRADOR_PASSWORD=... (opcional)
    python scripts/db/roles.py

`espe_app` (rol de la API) no puede hacer DDL ni UPDATE/DELETE sobre
auditoria.eventos, y solo tiene los privilegios por tabla/columna que usa la API
(identidad.usuarios/roles_asignados son de solo lectura). `espe_migrador` es
opcional: debe ejecutarse después de migrar; para una base nueva, migrar primero
como dueño/superusuario y luego aprovisionar. En bases existentes la propiedad
de tablas debe transferirla el DBA si corresponde.
"""
from __future__ import annotations

from psycopg import connect, errors, sql
from sqlalchemy.engine import make_url

APP_ROLE = "espe_app"
MIGRADOR_ROLE = "espe_migrador"
SCHEMAS_OPERATIVOS = ("identidad", "expedientes", "agenda")
SCHEMA_AUDITORIA = "auditoria"

# Privilegios mínimos por tabla para espe_app (la API no crea usuarios ni roles).
APP_TABLE_PRIVILEGES: dict[str, tuple[str, ...]] = {
    "identidad.usuarios": ("SELECT",),
    "identidad.roles_asignados": ("SELECT",),
    "identidad.sesiones": ("SELECT", "INSERT", "UPDATE"),
    "expedientes.carreras": ("SELECT", "INSERT", "UPDATE"),
    "expedientes.expedientes": ("SELECT", "INSERT", "UPDATE"),
    "expedientes.revisiones": ("SELECT", "INSERT"),
    "expedientes.documentos": ("SELECT", "INSERT"),
    "expedientes.entregas": ("SELECT", "INSERT", "UPDATE"),
    "expedientes.perfiles_criptograficos": ("SELECT", "INSERT", "UPDATE"),
    "agenda.sedes": ("SELECT", "INSERT", "UPDATE"),
    # UPDATE requerido por SELECT ... FOR UPDATE en reservar_cupo.
    "agenda.cupos": ("SELECT", "INSERT", "UPDATE"),
    "agenda.cierres": ("SELECT", "INSERT", "UPDATE"),
    "agenda.citas": ("SELECT", "INSERT", "UPDATE"),
    "agenda.reagendamientos": ("SELECT", "INSERT"),
    "agenda.calendario_versiones": ("SELECT", "INSERT", "UPDATE"),
    "agenda.feriados": ("SELECT", "INSERT"),
    "auditoria.eventos": ("SELECT", "INSERT"),
}
APP_COLUMN_PRIVILEGES: dict[str, dict[str, tuple[str, ...]]] = {
    "expedientes.documentos": {
        "UPDATE": ("estado_verificacion", "detalle_verificacion"),
    },
}

_NEGATIVE_CHECKS = {
    "ddl_denegado": "CREATE TABLE identidad._permiso_ddl (id integer)",
    "temp_table_denegado": "CREATE TEMP TABLE _permiso_temp (id integer)",
    "update_usuarios_denegado": "UPDATE identidad.usuarios SET activo = activo WHERE false",
    "insert_roles_denegado": (
        "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
        "SELECT id, 'uar' FROM identidad.usuarios WHERE false"
    ),
    "delete_expedientes_denegado": "DELETE FROM expedientes.expedientes WHERE false",
    "update_auditoria_denegado": "UPDATE auditoria.eventos SET tipo = tipo WHERE false",
    "delete_auditoria_denegado": "DELETE FROM auditoria.eventos WHERE false",
    "truncate_auditoria_denegado": "TRUNCATE TABLE auditoria.eventos",
    "update_documento_integridad_denegado": (
        "UPDATE expedientes.documentos SET sha256 = sha256 WHERE false"
    ),
}
_POSITIVE_CHECKS = {
    "lectura_auditoria_permitida": "SELECT 1 FROM auditoria.eventos LIMIT 1",
    "lectura_expedientes_permitida": "SELECT 1 FROM expedientes.expedientes LIMIT 1",
    "lectura_usuarios_permitida": "SELECT 1 FROM identidad.usuarios LIMIT 1",
    "actualizar_estado_verificacion_permitido": (
        "UPDATE expedientes.documentos "
        "SET estado_verificacion = estado_verificacion WHERE false"
    ),
    "actualizar_detalle_verificacion_permitido": (
        "UPDATE expedientes.documentos "
        "SET detalle_verificacion = detalle_verificacion WHERE false"
    ),
}


def to_psycopg_dsn(sqlalchemy_url: str) -> str:
    """Convierte postgresql+psycopg://... a postgresql://... para psycopg."""
    url = make_url(sqlalchemy_url)
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def dsn_for_role(admin_dsn: str, role: str, password: str) -> str:
    """Construye el DSN de un rol conservando host, puerto y base."""
    url = make_url(admin_dsn).set(username=role, password=password)
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _ensure_role(conn, role: str, password: str) -> None:
    ident = sql.Identifier(role)
    params = sql.SQL("LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION").format(
        sql.Literal(password)
    )
    exists = conn.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
    ).fetchone()
    if exists:
        conn.execute(sql.SQL("ALTER ROLE {} WITH ").format(ident) + params)
    else:
        conn.execute(sql.SQL("CREATE ROLE {} WITH ").format(ident) + params)


def provision_roles(
    admin_dsn: str,
    app_password: str,
    migrador_password: str | None = None,
) -> dict:
    """Crea/actualiza espe_app y aplica privilegios; opcionalmente espe_migrador.

    Debe ejecutarse con un rol dueño de las tablas o superusuario. Es idempotente.
    """
    if not app_password:
        raise ValueError("app_password es obligatorio")
    admin_pg = to_psycopg_dsn(admin_dsn)
    with connect(admin_pg, autocommit=True) as conn:
        dbname = conn.execute("SELECT current_database()").fetchone()[0]
        db = sql.Identifier(dbname)
        app = sql.Identifier(APP_ROLE)

        _ensure_role(conn, APP_ROLE, app_password)
        # La base no debe conservar CONNECT/TEMPORARY por defecto para PUBLIC.
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(db, app))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, app))

        for schema in (*SCHEMAS_OPERATIVOS, SCHEMA_AUDITORIA):
            sch = sql.Identifier(schema)
            conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(sch))
            conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(sch, app))
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sch, app))
            conn.execute(
                sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(sch)
            )
            conn.execute(
                sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(sch, app)
            )
            conn.execute(
                sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM PUBLIC").format(sch)
            )
            conn.execute(
                sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}").format(
                    sch, app
                )
            )

        # Privilegios explícitos por tabla: nada de escritura sobre usuarios/roles.
        for qualified_name, privileges in APP_TABLE_PRIVILEGES.items():
            schema, table = qualified_name.split(".", 1)
            if schema not in (*SCHEMAS_OPERATIVOS, SCHEMA_AUDITORIA):
                raise ValueError(f"Esquema no permitido: {schema}")
            conn.execute(
                sql.SQL("GRANT {} ON TABLE {}.{} TO {}").format(
                    sql.SQL(", ".join(privileges)),
                    sql.Identifier(schema),
                    sql.Identifier(table),
                    app,
                )
            )

        for qualified_name, column_privileges in APP_COLUMN_PRIVILEGES.items():
            schema, table = qualified_name.split(".", 1)
            if schema not in (*SCHEMAS_OPERATIVOS, SCHEMA_AUDITORIA):
                raise ValueError(f"Esquema no permitido: {schema}")
            for privilege, columns in column_privileges.items():
                column_sql = sql.SQL(", ").join(
                    sql.Identifier(column) for column in columns
                )
                conn.execute(
                    sql.SQL("REVOKE {} ({}) ON TABLE {}.{} FROM {}").format(
                        sql.SQL(privilege),
                        column_sql,
                        sql.Identifier(schema),
                        sql.Identifier(table),
                        app,
                    )
                )
                conn.execute(
                    sql.SQL("GRANT {} ({}) ON TABLE {}.{} TO {}").format(
                        sql.SQL(privilege),
                        column_sql,
                        sql.Identifier(schema),
                        sql.Identifier(table),
                        app,
                    )
                )

        # La API solo necesita la secuencia de auditoría para append_event.
        conn.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}"
            ).format(sql.Identifier(SCHEMA_AUDITORIA), app)
        )

        if migrador_password:
            mig = sql.Identifier(MIGRADOR_ROLE)
            _ensure_role(conn, MIGRADOR_ROLE, migrador_password)
            conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, mig))
            for schema in (*SCHEMAS_OPERATIVOS, SCHEMA_AUDITORIA):
                sch = sql.Identifier(schema)
                conn.execute(
                    sql.SQL("GRANT USAGE, CREATE ON SCHEMA {} TO {}").format(sch, mig)
                )
            # No se conceden DML sobre tablas existentes: el migrador solo tiene
            # DDL; para alterar tablas existentes debe ser su dueño (lo define el DBA).

        return {
            "database": dbname,
            "app_role": APP_ROLE,
            "migrador_role": MIGRADOR_ROLE if migrador_password else None,
        }


def verify_app_role(app_dsn: str) -> dict:
    """Comprueba en vivo que espe_app no puede DDL ni mutar la auditoría."""
    checks: dict[str, bool] = {}
    details: dict[str, str] = {}
    with connect(to_psycopg_dsn(app_dsn), autocommit=False) as conn:
        for name, statement in _NEGATIVE_CHECKS.items():
            try:
                conn.execute(statement)
            except errors.InsufficientPrivilege:
                checks[name] = True
            except Exception as exc:  # pragma: no cover - diagnóstico
                checks[name] = False
                details[name] = f"{type(exc).__name__}: {exc}"
            else:
                checks[name] = False
                details[name] = "la operación fue permitida"
            finally:
                conn.rollback()
        for name, statement in _POSITIVE_CHECKS.items():
            try:
                conn.execute(statement)
            except Exception as exc:  # pragma: no cover - diagnóstico
                checks[name] = False
                details[name] = f"{type(exc).__name__}: {exc}"
            else:
                checks[name] = True
            finally:
                conn.rollback()
    return {"ok": all(checks.values()), "checks": checks, "details": details}
