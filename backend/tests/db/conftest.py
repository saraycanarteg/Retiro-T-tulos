"""Pruebas de integración del esquema PostgreSQL (tarea C1).

Requieren una base de datos desechable:
    TEST_DATABASE_URL=postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test
Si no está definida, las pruebas se omiten (skip) para no romper la suite local
ni la de Alexander, que solo usa memoria.
"""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parents[2]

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
            "Defina TEST_DATABASE_URL para ejecutar las pruebas de esquema PostgreSQL"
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


@pytest.fixture(autouse=True)
def clean_db(db_engine):
    with db_engine.begin() as conn:
        conn.execute(
            text("TRUNCATE TABLE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE")
        )
    return db_engine
