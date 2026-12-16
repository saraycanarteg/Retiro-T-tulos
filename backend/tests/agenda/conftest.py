"""Limpieza de tablas para las pruebas de agenda y calendario (tarea C3)."""
import pytest
from sqlalchemy import text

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
