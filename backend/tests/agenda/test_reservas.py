"""Pruebas de cupos, reservas y reagendamientos (C3)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.agenda.calendario import (
    crear_version_calendario,
    feriados_nacionales_2027,
    publicar_version_calendario,
)
from app.modules.agenda.reservas import (
    AgendaError,
    CitaNoActiva,
    CupoNoDisponible,
    EstadoExpedienteInvalido,
    MomentoCancelacionInvalido,
    MotivoRequerido,
    cancelar_cita,
    cancelar_citas_por_cierre,
    crear_cupo,
    listar_cupos_disponibles,
    reservar_cupo,
)

AHORA = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _user(engine, username, rol):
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
          zona="America/Guayaquil", apertura="07:00:00", cierre="16:00:00"):
    with engine.begin() as conn:
        return str(
            conn.execute(
                text(
                    "INSERT INTO agenda.sedes "
                    "(nombre, provincia, canton, zona_horaria, hora_apertura, hora_cierre) "
                    "VALUES (:n, :p, :c, :z, CAST(:a AS time), CAST(:f AS time)) "
                    "RETURNING id"
                ),
                {"n": nombre, "p": provincia, "c": canton, "z": zona, "a": apertura, "f": cierre},
            ).scalar_one()
        )


def _expediente(engine, student_id, career_id, estado="LISTO_PARA_RETIRO"):
    with engine.begin() as conn:
        return str(
            conn.execute(
                text(
                    "INSERT INTO expedientes.expedientes "
                    "(estudiante_id, carrera_id, estado) "
                    "VALUES (CAST(:s AS uuid), CAST(:c AS uuid), :e) RETURNING id"
                ),
                {"s": student_id, "c": career_id, "e": estado},
            ).scalar_one()
        )


def _base(engine, estado="LISTO_PARA_RETIRO", sufijo="1"):
    uar = _user(engine, f"uar{sufijo}", "uar")
    student = _user(engine, f"est{sufijo}", "estudiante")
    with engine.begin() as conn:
        career = str(
            conn.execute(
                text(
                    "INSERT INTO expedientes.carreras (nombre) "
                    "VALUES (:n) RETURNING id"
                ),
                {"n": f"Carrera {sufijo}"},
            ).scalar_one()
        )
    case = _expediente(engine, student, career, estado)
    return {"uar": uar, "student": student, "career": career, "case": case}


def _publicar_2027(session, actor, feriados=None):
    version = crear_version_calendario(
        session,
        anio=2027,
        fuente="Calendario de prueba",
        feriados=feriados if feriados is not None else feriados_nacionales_2027(),
        creado_por=actor,
    )
    publicar_version_calendario(session, version_id=version, publicado_por=actor)


def _slot_iso(dia, hora="10:00:00"):
    return f"{dia.isoformat()}T{hora}-05:00"


def test_crear_cupo_respeta_horario_zona_y_calendario(db_engine):
    base = _base(db_engine)
    matriz = _sede(db_engine)

    with Session(db_engine) as session:
        _publicar_2027(session, base["uar"])
        session.commit()

        ok = crear_cupo(
            session,
            cupo_id="ok",
            sede_id=matriz,
            inicia_en=datetime.fromisoformat(_slot_iso(date(2027, 1, 4))),
            duracion_minutos=60,
            creado_por=base["uar"],
        )
        assert ok["id"] == "ok"

        invalidos = [
            ("temprano", _slot_iso(date(2027, 1, 4), "06:30:00"), 60),
            ("tarde", _slot_iso(date(2027, 1, 4), "15:30:00"), 60),
            ("sabado", _slot_iso(date(2027, 1, 2)), 60),
            ("feriado", _slot_iso(date(2027, 1, 1)), 60),
        ]
        for cupo_id, inicia, duracion in invalidos:
            with pytest.raises(AgendaError):
                crear_cupo(
                    session,
                    cupo_id=cupo_id,
                    sede_id=matriz,
                    inicia_en=datetime.fromisoformat(inicia),
                    duracion_minutos=duracion,
                )

        # Zona horaria de la sede: 07:00 en Galápagos (-06:00) es válido.
        galapagos = _sede(
            db_engine, "Galápagos", "Galápagos", "Santa Cruz", "Pacific/Galapagos"
        )
        ok_gal = crear_cupo(
            session,
            cupo_id="gal-ok",
            sede_id=galapagos,
            inicia_en=datetime.fromisoformat("2027-01-04T07:00:00-06:00"),
            duracion_minutos=60,
            creado_por=base["uar"],
        )
        assert ok_gal["id"] == "gal-ok"
        with pytest.raises(AgendaError):
            crear_cupo(
                session,
                cupo_id="gal-tarde",
                sede_id=galapagos,
                inicia_en=datetime.fromisoformat("2027-01-04T15:30:00-06:00"),
                duracion_minutos=60,
            )

        # Horario particular de la sede (08:00-12:00).
        ventana = _sede(
            db_engine, "Ventana", "Pichincha", "Quito", apertura="08:00:00", cierre="12:00:00"
        )
        with pytest.raises(AgendaError):
            crear_cupo(
                session,
                cupo_id="ventana-temprano",
                sede_id=ventana,
                inicia_en=datetime.fromisoformat(_slot_iso(date(2027, 1, 4), "07:30:00")),
                duracion_minutos=60,
            )
        ok_ventana = crear_cupo(
            session,
            cupo_id="ventana-ok",
            sede_id=ventana,
            inicia_en=datetime.fromisoformat(_slot_iso(date(2027, 1, 4), "08:00:00")),
            duracion_minutos=60,
            creado_por=base["uar"],
        )
        assert ok_ventana["id"] == "ventana-ok"
        session.commit()

    # El trigger de BD también rechaza un cupo fuera del horario de la sede.
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO agenda.cupos (id, sede_id, inicia_en, duracion_minutos) "
                    "VALUES ('ventana-trigger', CAST(:s AS uuid), "
                    "CAST(:i AS timestamptz), 60)"
                ),
                {"s": ventana, "i": _slot_iso(date(2027, 1, 4), "12:30:00")},
            )


def test_listar_disponibles_excluye_feriado_cierre_y_ocupado(db_engine):
    base = _base(db_engine)
    sede = _sede(db_engine)
    # Calendario con feriado local el lunes 4 de enero.
    feriados = feriados_nacionales_2027() + [
        {
            "fecha": date(2027, 1, 4),
            "tipo": "local",
            "ambito": "provincia",
            "provincia": "Pichincha",
            "motivo": "Feriado local de prueba",
            "fuente": "Municipio",
        }
    ]
    with Session(db_engine) as session:
        _publicar_2027(session, base["uar"], feriados)
        session.execute(
            text(
                "INSERT INTO agenda.cierres (dia, sede_id, motivo) "
                "VALUES (:d, CAST(:s AS uuid), 'Cierre institucional')"
            ),
            {"d": date(2027, 1, 6), "s": sede},
        )
        # Los cupos en feriado/cierre se insertan directo para probar el filtro
        # del listado (el trigger solo controla día/hora, no calendario).
        for cupo_id, dia in (
            ("s-feriado", date(2027, 1, 4)),
            ("s-cierre", date(2027, 1, 6)),
            ("s-ocupado", date(2027, 1, 5)),
            ("s-libre", date(2027, 1, 7)),
        ):
            session.execute(
                text(
                    "INSERT INTO agenda.cupos (id, sede_id, inicia_en, duracion_minutos) "
                    "VALUES (:id, CAST(:s AS uuid), CAST(:i AS timestamptz), 60)"
                ),
                {"id": cupo_id, "s": sede, "i": _slot_iso(dia)},
            )
        # Ocupa s-ocupado con una cita ACTIVA.
        session.execute(
            text(
                "INSERT INTO agenda.citas (expediente_id, cupo_id) "
                "VALUES (CAST(:e AS uuid), 's-ocupado')"
            ),
            {"e": base["case"]},
        )
        session.commit()

        disponibles = listar_cupos_disponibles(
            session, sede_id=sede, ahora=AHORA
        )
        assert [c["id"] for c in disponibles] == ["s-libre"]

        # También respeta el rango desde/hasta.
        assert listar_cupos_disponibles(
            session,
            sede_id=sede,
            desde=datetime(2027, 1, 8, tzinfo=timezone.utc),
            hasta=datetime(2027, 1, 9, tzinfo=timezone.utc),
            ahora=AHORA,
        ) == []


def test_reservar_reagendar_libera_y_exige_motivo(db_engine):
    base1 = _base(db_engine, sufijo="1")
    base2 = _base(db_engine, sufijo="2")
    sede = _sede(db_engine)

    with Session(db_engine) as session:
        _publicar_2027(session, base1["uar"])
        for cid, dia in (("s1", date(2027, 1, 4)), ("s2", date(2027, 1, 5))):
            crear_cupo(
                session,
                cupo_id=cid,
                sede_id=sede,
                inicia_en=datetime.fromisoformat(_slot_iso(dia)),
                creado_por=base1["uar"],
            )
        session.commit()

        primera = reservar_cupo(
            session,
            expediente_id=base1["case"],
            cupo_id="s1",
            actor_id=base1["student"],
            ahora=AHORA,
        )
        session.commit()
        assert primera["reagendada"] is False
        assert primera["cupo_id"] == "s1"
        estado = session.execute(
            text("SELECT estado FROM expedientes.expedientes WHERE id = CAST(:e AS uuid)"),
            {"e": base1["case"]},
        ).scalar_one()
        assert estado == "TURNO_AGENDADO"

        # Mismo cupo: idempotente, no duplica cita ni historial.
        repetida = reservar_cupo(
            session,
            expediente_id=base1["case"],
            cupo_id="s1",
            actor_id=base1["student"],
            ahora=AHORA,
        )
        assert repetida["cita_id"] == primera["cita_id"]
        assert repetida["reagendada"] is False
        assert session.execute(
            text("SELECT count(*) FROM agenda.citas WHERE expediente_id = CAST(:e AS uuid)"),
            {"e": base1["case"]},
        ).scalar_one() == 1

        with pytest.raises(MotivoRequerido):
            reservar_cupo(
                session,
                expediente_id=base1["case"],
                cupo_id="s2",
                actor_id=base1["student"],
                ahora=AHORA,
            )

        reagendada = reservar_cupo(
            session,
            expediente_id=base1["case"],
            cupo_id="s2",
            actor_id=base1["student"],
            motivo="  Cambio de fecha por viaje  ",
            ahora=AHORA,
        )
        session.commit()
        assert reagendada["reagendada"] is True
        assert reagendada["anterior_cupo_id"] == "s1"
        assert reagendada["cupo_id"] == "s2"

        estados = dict(
            session.execute(
                text(
                    "SELECT cupo_id, estado FROM agenda.citas "
                    "WHERE expediente_id = CAST(:e AS uuid)"
                ),
                {"e": base1["case"]},
            ).all()
        )
        assert estados == {"s1": "REAGENDADA", "s2": "ACTIVA"}

        historial = session.execute(
            text(
                "SELECT cita_anterior_id::text, cupo_anterior_id, cupo_nuevo_id, "
                "actor_id::text, motivo FROM agenda.reagendamientos"
            )
        ).mappings().one()
        assert historial["cupo_anterior_id"] == "s1"
        assert historial["cupo_nuevo_id"] == "s2"
        assert historial["actor_id"] == base1["student"]
        assert historial["motivo"] == "Cambio de fecha por viaje"

        # El cupo anterior quedó libre y otro expediente puede reservarlo.
        otra = reservar_cupo(
            session,
            expediente_id=base2["case"],
            cupo_id="s1",
            actor_id=base2["student"],
            ahora=AHORA,
        )
        session.commit()
        assert otra["cupo_id"] == "s1"


def test_reserva_rechaza_estado_invalido_y_cupo_pasado(db_engine):
    base_ok = _base(db_engine, sufijo="ok")
    base_solicitado = _base(db_engine, estado="SOLICITADO", sufijo="sol")
    sede = _sede(db_engine)
    with Session(db_engine) as session:
        _publicar_2027(session, base_ok["uar"])
        crear_cupo(
            session,
            cupo_id="pasado",
            sede_id=sede,
            inicia_en=datetime.fromisoformat(_slot_iso(date(2027, 1, 4))),
            creado_por=base_ok["uar"],
        )
        session.commit()

        with pytest.raises(EstadoExpedienteInvalido):
            reservar_cupo(
                session,
                expediente_id=base_solicitado["case"],
                cupo_id="pasado",
                actor_id=base_solicitado["student"],
                ahora=AHORA,
            )
        with pytest.raises(CupoNoDisponible):
            reservar_cupo(
                session,
                expediente_id=base_ok["case"],
                cupo_id="pasado",
                actor_id=base_ok["student"],
                ahora=datetime(2027, 1, 5, tzinfo=timezone.utc),
            )
        with pytest.raises(CupoNoDisponible):
            reservar_cupo(
                session,
                expediente_id=base_ok["case"],
                cupo_id="no-existe",
                actor_id=base_ok["student"],
                ahora=AHORA,
            )


def test_concurrencia_sobre_el_mismo_cupo_solo_una_reserva(db_engine):
    base1 = _base(db_engine, sufijo="c1")
    base2 = _base(db_engine, sufijo="c2")
    sede = _sede(db_engine)
    with Session(db_engine) as session:
        _publicar_2027(session, base1["uar"])
        crear_cupo(
            session,
            cupo_id="race",
            sede_id=sede,
            inicia_en=datetime.fromisoformat(_slot_iso(date(2027, 1, 4))),
            creado_por=base1["uar"],
        )
        session.commit()

    barrier = Barrier(2)

    def attempt(base):
        with Session(db_engine) as session:
            barrier.wait(timeout=5)
            try:
                result = reservar_cupo(
                    session,
                    expediente_id=base["case"],
                    cupo_id="race",
                    actor_id=base["student"],
                    ahora=AHORA,
                )
                session.commit()
                return ("ok", result)
            except Exception as exc:  # se devuelve para inspeccionar el fallo
                session.rollback()
                return ("error", exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (base1, base2)))

    ok = [r for status, r in results if status == "ok"]
    errors = [r for status, r in results if status == "error"]
    assert len(ok) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], CupoNoDisponible)

    with Session(db_engine) as session:
        activas = session.execute(
            text("SELECT count(*) FROM agenda.citas WHERE cupo_id = 'race' AND estado = 'ACTIVA'")
        ).scalar_one()
        assert activas == 1
        estados = dict(
            session.execute(
                text(
                    "SELECT id::text, estado FROM expedientes.expedientes "
                    "WHERE id IN (CAST(:a AS uuid), CAST(:b AS uuid))"
                ),
                {"a": base1["case"], "b": base2["case"]},
            ).all()
        )
        assert sorted(estados.values()) == ["LISTO_PARA_RETIRO", "TURNO_AGENDADO"]


def _estado_y_citas(session, case_id):
    estado = session.execute(
        text("SELECT estado FROM expedientes.expedientes WHERE id = CAST(:e AS uuid)"),
        {"e": case_id},
    ).scalar_one()
    citas = session.execute(
        text(
            "SELECT estado FROM agenda.citas WHERE expediente_id = CAST(:e AS uuid) "
            "ORDER BY creado_en"
        ),
        {"e": case_id},
    ).scalars().all()
    return estado, list(citas)


def test_cancelacion_anticipada_e_inasistencia_liberan_el_cupo(db_engine):
    base = _base(db_engine)
    matriz = _sede(db_engine)
    inicio = datetime.fromisoformat(_slot_iso(date(2027, 1, 4)))
    with Session(db_engine) as session:
        _publicar_2027(session, base["uar"])
        crear_cupo(session, cupo_id="c1", sede_id=matriz, inicia_en=inicio, creado_por=base["uar"])
        reservar_cupo(
            session, expediente_id=base["case"], cupo_id="c1", actor_id=base["student"], ahora=AHORA
        )
        session.commit()

        # Antes del turno no hay inasistencia posible.
        with pytest.raises(MomentoCancelacionInvalido):
            cancelar_cita(session, expediente_id=base["case"], inasistencia=True, ahora=AHORA)
        session.rollback()

        result = cancelar_cita(session, expediente_id=base["case"], ahora=AHORA)
        session.commit()
        assert result["cupo_id"] == "c1"
        assert _estado_y_citas(session, base["case"]) == ("LISTO_PARA_RETIRO", ["CANCELADA"])
        # El cupo cancelado vuelve a ofrecerse.
        assert "c1" in {c["id"] for c in listar_cupos_disponibles(session, ahora=AHORA)}
        with pytest.raises(EstadoExpedienteInvalido):
            cancelar_cita(session, expediente_id=base["case"], ahora=AHORA)
        session.rollback()

        # Nueva reserva; pasada la hora, solo se admite registrar la inasistencia.
        reservar_cupo(
            session, expediente_id=base["case"], cupo_id="c1", actor_id=base["student"], ahora=AHORA
        )
        session.commit()
        despues = datetime(2027, 1, 4, 16, 0, tzinfo=timezone.utc)
        with pytest.raises(MomentoCancelacionInvalido):
            cancelar_cita(session, expediente_id=base["case"], ahora=despues)
        session.rollback()
        cancelar_cita(session, expediente_id=base["case"], inasistencia=True, ahora=despues)
        session.commit()
        assert _estado_y_citas(session, base["case"]) == (
            "LISTO_PARA_RETIRO", ["CANCELADA", "CANCELADA"]
        )


def test_cancelar_sin_cita_activa_falla(db_engine):
    base = _base(db_engine, estado="TURNO_AGENDADO")
    with Session(db_engine) as session:
        with pytest.raises(CitaNoActiva):
            cancelar_cita(session, expediente_id=base["case"], ahora=AHORA)


def test_cierre_cancela_solo_citas_de_esa_sede_y_dia(db_engine):
    a = _base(db_engine, sufijo="a")
    b = _base(db_engine, sufijo="b")
    matriz = _sede(db_engine)
    otra = _sede(db_engine, nombre="Latacunga")
    dia = date(2027, 1, 4)
    with Session(db_engine) as session:
        _publicar_2027(session, a["uar"])
        crear_cupo(session, cupo_id="m1", sede_id=matriz,
                   inicia_en=datetime.fromisoformat(_slot_iso(dia)), creado_por=a["uar"])
        crear_cupo(session, cupo_id="l1", sede_id=otra,
                   inicia_en=datetime.fromisoformat(_slot_iso(dia)), creado_por=a["uar"])
        reservar_cupo(session, expediente_id=a["case"], cupo_id="m1", actor_id=a["student"], ahora=AHORA)
        reservar_cupo(session, expediente_id=b["case"], cupo_id="l1", actor_id=b["student"], ahora=AHORA)
        session.commit()

        canceladas = cancelar_citas_por_cierre(session, sede_id=matriz, dia=dia, ahora=AHORA)
        session.commit()
        assert canceladas == [{"case_id": a["case"], "slot_id": "m1"}]
        assert _estado_y_citas(session, a["case"]) == ("LISTO_PARA_RETIRO", ["CANCELADA"])
        assert _estado_y_citas(session, b["case"]) == ("TURNO_AGENDADO", ["ACTIVA"])
