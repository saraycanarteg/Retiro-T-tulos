"""Pruebas del calendario anual versionado y días hábiles (C3)."""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.agenda.calendario import (
    CalendarioError,
    CalendarioNoDisponible,
    TransicionCalendarioInvalida,
    VersionNoEncontrada,
    crear_version_calendario,
    es_dia_habil,
    feriados_nacionales_2027,
    listar_feriados_vigentes,
    obtener_version_vigente,
    publicar_version_calendario,
)


def _user(engine, username="uar-cal", rol="uar"):
    with engine.begin() as conn:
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
            {"u": uid, "r": rol},
        )
    return str(uid)


def _sede(engine, nombre="Matriz", provincia="Pichincha", canton="Rumiñahui",
          zona="America/Guayaquil"):
    with engine.begin() as conn:
        return str(
            conn.execute(
                text(
                    "INSERT INTO agenda.sedes (nombre, provincia, canton, zona_horaria) "
                    "VALUES (:n, :p, :c, :z) RETURNING id"
                ),
                {"n": nombre, "p": provincia, "c": canton, "z": zona},
            ).scalar_one()
        )


def _publicar_nacional_2027(session, actor_id, ahora=None):
    vid = crear_version_calendario(
        session,
        anio=2027,
        fuente="Calendario oficial de feriados nacionales 2025-2030",
        feriados=feriados_nacionales_2027(),
        creado_por=actor_id,
    )
    publicar_version_calendario(
        session, version_id=vid, publicado_por=actor_id, ahora=ahora
    )
    return vid


def test_version_se_publica_y_reemplaza_la_anterior(db_engine):
    actor = _user(db_engine)
    ahora = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
    with Session(db_engine) as session:
        v1 = crear_version_calendario(
            session,
            anio=2027,
            fuente="Fuente A",
            feriados=feriados_nacionales_2027(),
            creado_por=actor,
        )
        assert obtener_version_vigente(session, 2027) is None
        publicar_version_calendario(
            session, version_id=v1, publicado_por=actor, ahora=ahora
        )
        session.commit()

        vigente = obtener_version_vigente(session, 2027)
        assert str(vigente["id"]) == v1
        assert vigente["version"] == 1
        assert len(listar_feriados_vigentes(session, 2027)) == 11

        v2 = crear_version_calendario(
            session,
            anio=2027,
            fuente="Fuente B",
            feriados=[
                {
                    "fecha": date(2027, 1, 1),
                    "tipo": "nacional",
                    "ambito": "nacional",
                    "motivo": "Año Nuevo",
                    "fuente": "Fuente B",
                }
            ],
            creado_por=actor,
        )
        publicar_version_calendario(
            session, version_id=v2, publicado_por=actor, ahora=ahora
        )
        session.commit()

        vigente = obtener_version_vigente(session, 2027)
        assert str(vigente["id"]) == v2
        assert vigente["version"] == 2
        estados = dict(
            session.execute(
                text(
                    "SELECT id::text, estado FROM agenda.calendario_versiones "
                    "WHERE anio = 2027"
                )
            ).all()
        )
        assert estados[v1] == "reemplazado"
        assert estados[v2] == "vigente"

        # Publicar de nuevo la misma versión vigente es idempotente.
        again = publicar_version_calendario(session, version_id=v2, publicado_por=actor)
        assert again["estado"] == "vigente"
        # Una versión reemplazada ya no se puede publicar.
        with pytest.raises(TransicionCalendarioInvalida):
            publicar_version_calendario(session, version_id=v1, publicado_por=actor)
        with pytest.raises(VersionNoEncontrada):
            publicar_version_calendario(
                session,
                version_id="00000000-0000-0000-0000-000000000000",
                publicado_por=actor,
            )


def test_validacion_de_anio_y_fecha_de_feriado():
    # Validaciones previas a tocar la base (no requieren DB).
    class DummySession:
        def execute(self, *args, **kwargs):
            raise AssertionError("no debe consultar la BD para datos inválidos")

    dummy = DummySession()
    with pytest.raises(CalendarioError):
        crear_version_calendario(
            dummy, anio=1999, fuente="x", feriados=[]
        )
    with pytest.raises(CalendarioError):
        crear_version_calendario(
            dummy, anio=2027, fuente=" ", feriados=[]
        )
    with pytest.raises(CalendarioError):
        crear_version_calendario(
            dummy,
            anio=2027,
            fuente="x",
            feriados=[
                {
                    "fecha": date(2026, 1, 1),
                    "tipo": "nacional",
                    "ambito": "nacional",
                    "motivo": "fuera de año",
                }
            ],
        )


def test_bloquea_nacional_local_canton_sede_y_cierre(db_engine):
    actor = _user(db_engine)
    matriz = _sede(db_engine, "Matriz", "Pichincha", "Rumiñahui")
    quito = _sede(db_engine, "Quito", "Pichincha", "Quito")
    guayas = _sede(db_engine, "Guayaquil", "Guayas", "Guayaquil")

    with Session(db_engine) as session:
        _publicar_nacional_2027(session, actor)
        v2 = crear_version_calendario(
            session,
            anio=2027,
            fuente="Fuente local",
            feriados=feriados_nacionales_2027()
            + [
                {
                    "fecha": date(2027, 7, 5),
                    "tipo": "local",
                    "ambito": "provincia",
                    "provincia": "Pichincha",
                    "motivo": "Fiesta provincial",
                    "fuente": "Municipio",
                },
                {
                    "fecha": date(2027, 7, 6),
                    "tipo": "local",
                    "ambito": "canton",
                    "provincia": "Pichincha",
                    "canton": "Rumiñahui",
                    "motivo": "Fiesta cantonal",
                    "fuente": "Municipio",
                },
                {
                    "fecha": date(2027, 7, 7),
                    "tipo": "cierre_institucional",
                    "ambito": "sede",
                    "sede_id": guayas,
                    "motivo": "Cierre institucional",
                    "fuente": "Resolución ESPE",
                },
            ],
            creado_por=actor,
        )
        publicar_version_calendario(session, version_id=v2, publicado_por=actor)
        session.commit()

        # Feriado nacional: bloquea todas las sedes.
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 1, 1)) is False
        assert es_dia_habil(session, sede_id=guayas, dia=date(2027, 1, 1)) is False
        # Lunes ordinario.
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 1, 4)) is True
        # Fin de semana.
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 1, 2)) is False
        # Local por provincia: bloquea Matriz y Quito, no Guayas.
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 7, 5)) is False
        assert es_dia_habil(session, sede_id=quito, dia=date(2027, 7, 5)) is False
        assert es_dia_habil(session, sede_id=guayas, dia=date(2027, 7, 5)) is True
        # Local por cantón: solo Rumiñahui.
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 7, 6)) is False
        assert es_dia_habil(session, sede_id=quito, dia=date(2027, 7, 6)) is True
        # Cierre institucional por sede.
        assert es_dia_habil(session, sede_id=guayas, dia=date(2027, 7, 7)) is False
        assert es_dia_habil(session, sede_id=quito, dia=date(2027, 7, 7)) is True

        # Cierre puntual en agenda.cierres (flujo /calendar/closures).
        session.execute(
            text(
                "INSERT INTO agenda.cierres (dia, sede_id, motivo) "
                "VALUES (:d, CAST(:s AS uuid), 'Cierre extraordinario')"
            ),
            {"d": date(2027, 7, 8), "s": matriz},
        )
        session.commit()
        assert es_dia_habil(session, sede_id=matriz, dia=date(2027, 7, 8)) is False
        assert es_dia_habil(session, sede_id=quito, dia=date(2027, 7, 8)) is True


def test_fallback_nacional_sin_version_publicada(db_engine):
    sede = _sede(db_engine)
    with Session(db_engine) as session:
        assert es_dia_habil(session, sede_id=sede, dia=date(2027, 5, 24)) is False
        assert es_dia_habil(session, sede_id=sede, dia=date(2027, 5, 25)) is True
        # 2026 también tiene respaldo: el 24 de mayo (domingo) se traslada al lunes 25.
        assert es_dia_habil(session, sede_id=sede, dia=date(2026, 5, 25)) is False
        assert es_dia_habil(session, sede_id=sede, dia=date(2026, 5, 26)) is True
        assert es_dia_habil(session, sede_id=sede, dia=date(2026, 12, 25)) is False
        # Sin calendario publicado ni respaldo integrado no se asume día hábil.
        with pytest.raises(CalendarioNoDisponible):
            es_dia_habil(session, sede_id=sede, dia=date(2029, 5, 28))
