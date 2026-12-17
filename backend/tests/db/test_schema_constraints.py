"""Pruebas de claves, restricciones y reglas del esquema C1."""
from hashlib import sha256

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError


def _insert_user(engine, username="estudiante1", roles=("estudiante",)):
    with engine.begin() as conn:
        uid = conn.execute(
            text(
                "INSERT INTO identidad.usuarios (usuario, nombre_visible) "
                "VALUES (:u, :u) RETURNING id"
            ),
            {"u": username},
        ).scalar_one()
        for role in roles:
            conn.execute(
                text(
                    "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
                    "VALUES (:id, :rol)"
                ),
                {"id": uid, "rol": role},
            )
    return uid


def _insert_career(engine, nombre="Ingeniería de Software", ces_estado="vigente"):
    with engine.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre, ces_estado) "
                "VALUES (:n, :e) RETURNING id"
            ),
            {"n": nombre, "e": ces_estado},
        ).scalar_one()


def _insert_case(engine, student_id, career_id, estado="SOLICITADO"):
    with engine.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO expedientes.expedientes "
                "(estudiante_id, carrera_id, estado) VALUES (:s, :c, :e) RETURNING id"
            ),
            {"s": student_id, "c": career_id, "e": estado},
        ).scalar_one()


def _insert_sede(engine, nombre="Matriz"):
    with engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO agenda.sedes (nombre) VALUES (:n) RETURNING id"),
            {"n": nombre},
        ).scalar_one()


def _insert_cupo(engine, cupo_id, sede_id, inicia_en, duracion=60, creado_por=None):
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO agenda.cupos "
                "(id, sede_id, inicia_en, duracion_minutos, creado_por) "
                "VALUES (:id, :sede, CAST(:inicia AS timestamptz), :dur, :actor)"
            ),
            {
                "id": cupo_id,
                "sede": sede_id,
                "inicia": inicia_en,
                "dur": duracion,
                "actor": creado_por,
            },
        )


def test_migracion_crea_esquemas_y_tablas_esperadas(db_engine):
    inspector = inspect(db_engine)
    expected = {
        "identidad": {"usuarios", "roles_asignados", "sesiones"},
        "expedientes": {
            "carreras",
            "expedientes",
            "revisiones",
            "documentos",
            "entregas",
            "perfiles_criptograficos",
        },
        "agenda": {
            "sedes",
            "cupos",
            "cierres",
            "citas",
            "reagendamientos",
            "calendario_versiones",
            "feriados",
        },
        "auditoria": {"eventos"},
    }
    for schema, tables in expected.items():
        assert tables <= set(inspector.get_table_names(schema=schema))

    with db_engine.connect() as conn:
        revision = conn.execute(
            text("SELECT version_num FROM public.alembic_version")
        ).scalar_one()
    assert revision == "0006_evidencia_revision"


def test_estado_de_expediente_y_roles_validos(db_engine):
    student = _insert_user(db_engine)
    career = _insert_career(db_engine)

    case_id = _insert_case(db_engine, student, career)
    assert case_id is not None

    with pytest.raises(IntegrityError):
        _insert_case(db_engine, student, career, estado="ESTADO_INEXISTENTE")

    with pytest.raises(IntegrityError):
        _insert_user(db_engine, "otro", roles=("superadmin",))


def test_revision_rechazada_exige_motivo(db_engine):
    student = _insert_user(db_engine)
    director = _insert_user(db_engine, "director1", roles=("director",))
    career = _insert_career(db_engine)
    case_id = _insert_case(db_engine, student, career)

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO expedientes.revisiones "
                    "(expediente_id, etapa, actor_id, aprobado, motivo) "
                    "VALUES (:e, 'curricular', :a, false, '')"
                ),
                {"e": case_id, "a": director},
            )

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO expedientes.revisiones "
                "(expediente_id, etapa, actor_id, aprobado, motivo) "
                "VALUES (:e, 'curricular', :a, false, 'Falta acta de grado')"
            ),
            {"e": case_id, "a": director},
        )
        count = conn.execute(
            text("SELECT count(*) FROM expedientes.revisiones WHERE expediente_id = :e"),
            {"e": case_id},
        ).scalar_one()
    assert count == 1


def test_documentos_reglas_de_emisor_hash_y_duplicados(db_engine):
    student = _insert_user(db_engine)
    career = _insert_career(db_engine)
    case_id = _insert_case(db_engine, student, career)
    good_hash = sha256(b"acta ficticia").hexdigest()

    def insert_doc(tipo, emisor_rol, digest, version=1):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO expedientes.documentos "
                    "(expediente_id, tipo, version, sha256, emisor_rol, emisor_id) "
                    "VALUES (:e, :t, :v, :h, :r, :i)"
                ),
                {
                    "e": case_id,
                    "t": tipo,
                    "v": version,
                    "h": digest,
                    "r": emisor_rol,
                    "i": f"{emisor_rol}-1",
                },
            )

    # Solo UAR/sistema puede subir actas; solo SENESCYT puede depositar resoluciones.
    with pytest.raises(IntegrityError):
        insert_doc("acta", "senescyt", good_hash)
    with pytest.raises(IntegrityError):
        insert_doc("resolucion", "uar", good_hash)
    with pytest.raises(IntegrityError):
        insert_doc("acta", "director", good_hash)
    with pytest.raises(IntegrityError):
        insert_doc("acta", "uar", "no-es-sha256")

    insert_doc("acta", "uar", good_hash)

    # Mismo tipo + mismo hash no crea una segunda versión (idempotencia/duplicado).
    with pytest.raises(IntegrityError):
        insert_doc("acta", "uar", good_hash, version=2)

    # Mismo tipo, contenido distinto y nueva versión sí se permite.
    other_hash = sha256(b"acta corregida").hexdigest()
    insert_doc("acta", "uar", other_hash, version=2)

    # Una resolución válida de SENESCYT se acepta.
    insert_doc("resolucion", "senescyt", sha256(b"resolucion").hexdigest())

    with db_engine.connect() as conn:
        assert conn.execute(
            text("SELECT count(*) FROM expedientes.documentos WHERE expediente_id = :e"),
            {"e": case_id},
        ).scalar_one() == 3


def test_cupos_respetan_jornada_y_dias_habiles(db_engine):
    uar = _insert_user(db_engine, "uar1", roles=("uar",))
    sede = _insert_sede(db_engine)

    # Lunes 4 de enero de 2027, dentro de 07:00–16:00 (America/Guayaquil).
    _insert_cupo(db_engine, "ok-1000", sede, "2027-01-04T10:00:00-05:00", 60, uar)
    # 15:45 + 15 min termina exactamente a las 16:00: permitido.
    _insert_cupo(db_engine, "ok-1545", sede, "2027-01-04T15:45:00-05:00", 15, uar)

    invalid = [
        ("temprano", "2027-01-04T06:30:00-05:00", 60),
        ("tarde", "2027-01-04T15:30:00-05:00", 60),
        ("sabado", "2027-01-02T10:00:00-05:00", 60),
        ("duracion-invalida", "2027-01-04T11:00:00-05:00", 10),
    ]
    for cupo_id, inicia, duracion in invalid:
        with pytest.raises(IntegrityError):
            _insert_cupo(db_engine, cupo_id, sede, inicia, duracion, uar)

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO agenda.sedes (nombre, hora_cierre) "
                    "VALUES ('Sede inválida', TIME '17:00:00')"
                )
            )


def test_cita_activa_unica_y_entrega_unica(db_engine):
    student = _insert_user(db_engine)
    other_student = _insert_user(db_engine, "estudiante2")
    uar = _insert_user(db_engine, "uar1", roles=("uar",))
    career = _insert_career(db_engine)
    case_id = _insert_case(db_engine, student, career, estado="TURNO_AGENDADO")
    other_case = _insert_case(db_engine, other_student, career, estado="TURNO_AGENDADO")
    sede = _insert_sede(db_engine)
    _insert_cupo(db_engine, "s1", sede, "2027-01-04T10:00:00-05:00", 60, uar)
    _insert_cupo(db_engine, "s2", sede, "2027-01-04T11:00:00-05:00", 60, uar)

    with db_engine.begin() as conn:
        cita_id = conn.execute(
            text(
                "INSERT INTO agenda.citas (expediente_id, cupo_id) "
                "VALUES (:e, 's1') RETURNING id"
            ),
            {"e": case_id},
        ).scalar_one()

    # Un expediente no puede tener dos citas ACTIVAS.
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO agenda.citas (expediente_id, cupo_id) "
                    "VALUES (:e, 's2')"
                ),
                {"e": case_id},
            )

    # Un cupo no puede tener dos citas ACTIVAS.
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO agenda.citas (expediente_id, cupo_id) "
                    "VALUES (:e, 's1')"
                ),
                {"e": other_case},
            )

    # No se registra entrega sin cotejo de identidad.
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO expedientes.entregas "
                    "(expediente_id, cita_id, ureg_actor_id, receptor, identidad_verificada) "
                    "VALUES (:e, :c, :a, 'estudiante', false)"
                ),
                {"e": case_id, "c": cita_id, "a": uar},
            )

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO expedientes.entregas "
                "(expediente_id, cita_id, ureg_actor_id, receptor, identidad_verificada) "
                "VALUES (:e, :c, :a, 'estudiante', true)"
            ),
            {"e": case_id, "c": cita_id, "a": uar},
        )

    # Segunda entrega del mismo expediente: prohibida por UNIQUE(expediente_id).
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO expedientes.entregas "
                    "(expediente_id, cita_id, ureg_actor_id, receptor, identidad_verificada) "
                    "VALUES (:e, :c, :a, 'estudiante', true)"
                ),
                {"e": case_id, "c": cita_id, "a": uar},
            )


def test_auditoria_rechaza_hashes_invalidos(db_engine):
    student = _insert_user(db_engine)
    career = _insert_career(db_engine)
    case_id = _insert_case(db_engine, student, career)
    genesis = "0" * 64
    event_hash = sha256(b"evento-1").hexdigest()

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO auditoria.eventos "
                "(expediente_id, tipo, actor_id, actor_rol, prev_hash, event_hash) "
                "VALUES (:e, 'solicitud', 'estudiante1', 'estudiante', :p, :h)"
            ),
            {"e": case_id, "p": genesis, "h": event_hash},
        )

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO auditoria.eventos "
                    "(expediente_id, tipo, actor_id, actor_rol, prev_hash, event_hash) "
                    "VALUES (:e, 'revision', 'director1', 'director', :p, 'no-hex')"
                ),
                {"e": case_id, "p": event_hash},
            )
