"""Fixtures de integración API + PostgreSQL (C6)."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.roles import dsn_for_role, provision_roles
from app.main import create_app

APP_PASSWORD = "app_local_test_password"

TABLES = (
    "auditoria.eventos",
    "expedientes.entregas",
    "agenda.reagendamientos",
    "agenda.citas",
    "agenda.feriados",
    "agenda.calendario_versiones",
    "agenda.cierres",
    "agenda.cupos",
    "agenda.sedes",
    "expedientes.revisiones",
    "expedientes.documentos",
    "identidad.sesiones",
    "identidad.roles_asignados",
    "expedientes.expedientes",
    "expedientes.carreras",
    "identidad.usuarios",
)


@pytest.fixture(autouse=True)
def clean_db(db_engine):
    with db_engine.begin() as conn:
        conn.execute(
            text("TRUNCATE TABLE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE")
        )
    return db_engine


@pytest.fixture(scope="session")
def app_dsn(db_engine):
    admin_url = os.environ["TEST_DATABASE_URL"]
    provision_roles(admin_dsn=admin_url, app_password=APP_PASSWORD)
    return dsn_for_role(admin_url, "espe_app", APP_PASSWORD)


@pytest.fixture
def pg_client(app_dsn):
    app = create_app(app_dsn)
    # HTTPS simulado para que la cookie Secure por defecto se comporte como en prod.
    with TestClient(app, base_url="https://testserver") as client:
        yield client
    app.state.backend.close()
