"""Fixtures de integración para roles PostgreSQL (tarea C2)."""
import os

import pytest
from sqlalchemy import text

from app.db.roles import MIGRADOR_ROLE, dsn_for_role, provision_roles

APP_PASSWORD = "app_local_test_password"
MIGRADOR_PASSWORD = "migrador_local_test_password"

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
def provisioned_roles(db_engine):
    admin_url = os.environ["TEST_DATABASE_URL"]
    provision_roles(
        admin_dsn=admin_url,
        app_password=APP_PASSWORD,
        migrador_password=MIGRADOR_PASSWORD,
    )
    return {
        "admin_url": admin_url,
        "app_dsn": dsn_for_role(admin_url, "espe_app", APP_PASSWORD),
        "migrador_dsn": dsn_for_role(admin_url, MIGRADOR_ROLE, MIGRADOR_PASSWORD),
    }
