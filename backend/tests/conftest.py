"""Fixtures compartidas de integración PostgreSQL.

Solo se activan si TEST_DATABASE_URL está definida; las pruebas que no usan
`db_engine` (por ejemplo la suite en memoria de Alexander) no se ven afectadas.
"""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]

SCHEMAS = ("auditoria", "agenda", "expedientes", "identidad")
TABLES = (
    "auditoria.eventos",
    "expedientes.entregas",
    "agenda.reagendamientos",
    "agenda.citas",
    "agenda.cierres",
    "agenda.cupos",
    "agenda.sedes",
    "expedientes.revisiones",
    "expedientes.documentos",
    "expedientes.perfiles_criptograficos",
    "identidad.sesiones",
    "identidad.roles_asignados",
    "expedientes.expedientes",
    "expedientes.carreras",
    "identidad.usuarios",
)


@pytest.fixture(scope="session")
def db_engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip(
            "Defina TEST_DATABASE_URL para ejecutar las pruebas de integración PostgreSQL"
        )

    dbname = (make_url(url).database or "").lower()
    if "test" not in dbname and os.getenv("ESPE_ALLOW_NON_TEST_DB", "0") != "1":
        raise RuntimeError(
            "TEST_DATABASE_URL debe apuntar a una base de pruebas (nombre con 'test'); "
            "use ESPE_ALLOW_NON_TEST_DB=1 solo si acepta borrar sus esquemas"
        )
    if os.getenv("ESPE_ALLOW_NON_TEST_DB", "0") == "1" and "test" not in dbname:
        import warnings

        warnings.warn(
            "Pruebas de integración sobre base NO desechable por ESPE_ALLOW_NON_TEST_DB=1",
            RuntimeWarning,
        )

    engine = create_engine(url, future=True)

    # Base limpia y migración desde cero para probar reproducibilidad.
    with engine.begin() as conn:
        for schema in SCHEMAS:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        conn.execute(text("DROP TABLE IF EXISTS public.alembic_version CASCADE"))

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    os.environ["DATABASE_MIGRATION_URL"] = url
    command.upgrade(cfg, "head")

    yield engine
    engine.dispose()
