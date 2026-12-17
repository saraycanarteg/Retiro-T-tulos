"""Cupos y reservas/reagendamientos transaccionales (C3).

La reserva válida en servidor: bloquea el expediente y el cupo con FOR UPDATE,
verifica estado, fecha futura, horario/zona de la sede, calendario/cierres y
ocupa el cupo dentro de la misma transacción. El índice único parcial de citas
ACTIVAS es la última barrera contra dobles reservas.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from .calendario import (
    CalendarioError, SedeNoEncontrada,
    _sede_row,
    es_dia_habil,
    validar_horario_cupo,
)


class AgendaError(ValueError):
    """Error de negocio de agenda."""


class CupoNoDisponible(AgendaError):
    pass


class MotivoRequerido(AgendaError):
    pass


class EstadoExpedienteInvalido(AgendaError):
    pass


class ExpedienteNoEncontrado(AgendaError):
    pass


def _to_utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise ValueError("La fecha debe incluir zona horaria")
    return value.astimezone(timezone.utc)


def _validar_dia_y_horario(
    session: Session, sede: dict[str, Any], inicia_en: datetime, duracion_minutos: int
) -> None:
    try:
        inicio_local, _ = validar_horario_cupo(sede, inicia_en, duracion_minutos)
    except Exception as exc:
        raise AgendaError(str(exc)) from exc
    if not _dia_habil(session, sede_id=str(sede["id"]), dia=inicio_local.date()):
        raise AgendaError("La fecha no es hábil para la sede (feriado o cierre)")


def crear_cupo(
    session: Session,
    *,
    cupo_id: str,
    sede_id: str,
    inicia_en: datetime,
    duracion_minutos: int = 60,
    creado_por: str | None = None,
) -> dict[str, Any]:
    """Crea un cupo validando sede, zona horaria, horario, día y calendario."""
    if not isinstance(cupo_id, str) or not (1 <= len(cupo_id.strip()) <= 80):
        raise AgendaError("Identificador de cupo inválido")
    if inicia_en.tzinfo is None:
        raise ValueError("inicia_en debe incluir zona horaria")
    try:
        sede = dict(_sede_row(session, sede_id))
    except SedeNoEncontrada as exc:
        raise AgendaError(str(exc)) from exc
    try:
        _validar_dia_y_horario(session, sede, inicia_en, duracion_minutos)
    except AgendaError:
        raise
    except Exception as exc:
        raise AgendaError(str(exc)) from exc
    row = session.execute(
        text(
            """
            INSERT INTO agenda.cupos
                (id, sede_id, inicia_en, duracion_minutos, creado_por)
            VALUES
                (:id, CAST(:sede AS uuid), CAST(:inicia AS timestamptz),
                 :duracion, CAST(:creado_por AS uuid))
            RETURNING id, sede_id, inicia_en, duracion_minutos
            """
        ),
        {
            "id": cupo_id.strip(),
            "sede": str(sede_id),
            "inicia": inicia_en.astimezone(timezone.utc).isoformat(),
            "duracion": int(duracion_minutos),
            "creado_por": str(creado_por) if creado_por else None,
        },
    ).mappings().one()
    return dict(row)


def listar_cupos_disponibles(
    session: Session,
    *,
    sede_id: str | None = None,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    ahora: datetime | None = None,
) -> list[dict[str, Any]]:
    """Cupos futuros sin cita ACTIVA, hábiles y dentro del horario de su sede."""
    ahora_utc = _to_utc(ahora)
    desde_utc = _to_utc(desde) if desde is not None else ahora_utc
    hasta_utc = _to_utc(hasta) if hasta is not None else None
    params: dict[str, Any] = {"desde": desde_utc.isoformat()}
    filters = [
        "cu.inicia_en > CAST(:desde AS timestamptz)",
        "c.id IS NULL",
    ]
    if hasta_utc is not None:
        filters.append("cu.inicia_en < CAST(:hasta AS timestamptz)")
        params["hasta"] = hasta_utc.isoformat()
    if sede_id is not None:
        filters.append("cu.sede_id = CAST(:sede AS uuid)")
        params["sede"] = str(sede_id)
    rows = session.execute(
        text(
            f"""
            SELECT cu.id, cu.sede_id, cu.inicia_en, cu.duracion_minutos,
                   s.nombre AS sede_nombre, s.zona_horaria, s.hora_apertura,
                   s.hora_cierre, s.provincia, s.canton
            FROM agenda.cupos AS cu
            JOIN agenda.sedes AS s ON s.id = cu.sede_id
            LEFT JOIN agenda.citas AS c
                   ON c.cupo_id = cu.id AND c.estado = 'ACTIVA'
            WHERE {' AND '.join(filters)}
            ORDER BY cu.inicia_en ASC
            """
        ),
        params,
    ).mappings().all()
    disponibles: list[dict[str, Any]] = []
    for row in rows:
        sede = {
            "id": row["sede_id"],
            "nombre": row["sede_nombre"],
            "provincia": row["provincia"],
            "canton": row["canton"],
            "zona_horaria": row["zona_horaria"],
            "hora_apertura": row["hora_apertura"],
            "hora_cierre": row["hora_cierre"],
        }
        try:
            _validar_dia_y_horario(session, sede, row["inicia_en"], row["duracion_minutos"])
        except AgendaError:
            continue
        disponibles.append(
            {
                "id": row["id"],
                "site": row["sede_nombre"],
                "sede_id": str(row["sede_id"]),
                "inicia_en": row["inicia_en"],
                "duracion_minutos": row["duracion_minutos"],
            }
        )
    return disponibles


def reservar_cupo(
    session: Session,
    *,
    expediente_id: str,
    cupo_id: str,
    actor_id: str,
    motivo: str = "",
    ahora: datetime | None = None,
) -> dict[str, Any]:
    """Reserva o reagenda un cupo de forma atómica.

    - Bloquea primero el expediente y luego el cupo (evita dobles reservas).
    - Si el expediente ya tiene cita ACTIVA en otro cupo, exige motivo y conserva
      el historial en agenda.reagendamientos; el cupo anterior queda libre.
    - Si repite el mismo cupo activo, devuelve la cita existente sin duplicar.
    - No hace commit; el llamador controla la transacción.
    """
    ahora_utc = _to_utc(ahora)
    motivo = (motivo or "").strip()
    cupo_id = str(cupo_id).strip()

    expediente = session.execute(
        text(
            """
            SELECT id, estado, version
            FROM expedientes.expedientes
            WHERE id = CAST(:id AS uuid)
            FOR UPDATE
            """
        ),
        {"id": str(expediente_id)},
    ).mappings().first()
    if expediente is None:
        raise ExpedienteNoEncontrado(f"Expediente inexistente: {expediente_id}")
    if expediente["estado"] not in ("LISTO_PARA_RETIRO", "TURNO_AGENDADO"):
        raise EstadoExpedienteInvalido("El título no está disponible para agendar")

    cupo = session.execute(
        text(
            """
            SELECT cu.id, cu.sede_id, cu.inicia_en, cu.duracion_minutos
            FROM agenda.cupos AS cu
            WHERE cu.id = :cupo_id
            FOR UPDATE
            """
        ),
        {"cupo_id": str(cupo_id)},
    ).mappings().first()
    if cupo is None:
        raise CupoNoDisponible("Cupo inexistente")
    if cupo["inicia_en"] <= ahora_utc:
        raise CupoNoDisponible("El cupo ya no está disponible")

    try:
        sede = dict(_sede_row(session, str(cupo["sede_id"])))
        _validar_dia_y_horario(session, sede, cupo["inicia_en"], cupo["duracion_minutos"])
    except AgendaError:
        raise
    except Exception as exc:
        raise AgendaError(str(exc)) from exc

    cita_actual = session.execute(
        text(
            """
            SELECT id, cupo_id
            FROM agenda.citas
            WHERE expediente_id = CAST(:expediente AS uuid) AND estado = 'ACTIVA'
            FOR UPDATE
            """
        ),
        {"expediente": str(expediente_id)},
    ).mappings().first()

    if cita_actual is not None and cita_actual["cupo_id"] == str(cupo_id):
        return {
            "cita_id": str(cita_actual["id"]),
            "cupo_id": str(cupo_id),
            "estado": "TURNO_AGENDADO",
            "reagendada": False,
            "anterior_cupo_id": str(cita_actual["cupo_id"]),
            "idempotente": True,
        }

    if cita_actual is not None and not motivo:
        raise MotivoRequerido("El reagendamiento requiere motivo")
    if cita_actual is None and expediente["estado"] != "LISTO_PARA_RETIRO":
        raise EstadoExpedienteInvalido("El expediente no tiene una cita activa válida")

    ocupado = session.execute(
        text(
            """
            SELECT 1 FROM agenda.citas
            WHERE cupo_id = :cupo_id AND estado = 'ACTIVA'
            LIMIT 1
            """
        ),
        {"cupo_id": str(cupo_id)},
    ).first()
    if ocupado is not None:
        raise CupoNoDisponible("El cupo ya fue reservado por otro expediente")

    anterior_cupo_id: str | None = None
    if cita_actual is not None:
        anterior_cupo_id = str(cita_actual["cupo_id"])
        session.execute(
            text(
                "UPDATE agenda.citas SET estado = 'REAGENDADA' "
                "WHERE id = CAST(:id AS uuid)"
            ),
            {"id": str(cita_actual["id"])},
        )

    nueva_cita = session.execute(
        text(
            """
            INSERT INTO agenda.citas (expediente_id, cupo_id, estado)
            VALUES (CAST(:expediente AS uuid), :cupo_id, 'ACTIVA')
            RETURNING id
            """
        ),
        {"expediente": str(expediente_id), "cupo_id": str(cupo_id)},
    ).scalar_one()

    if cita_actual is not None:
        session.execute(
            text(
                """
                INSERT INTO agenda.reagendamientos
                    (expediente_id, cita_anterior_id, cupo_anterior_id,
                     cupo_nuevo_id, actor_id, motivo)
                VALUES
                    (CAST(:expediente AS uuid), CAST(:cita_anterior AS uuid),
                     :cupo_anterior, :cupo_nuevo, CAST(:actor AS uuid), :motivo)
                """
            ),
            {
                "expediente": str(expediente_id),
                "cita_anterior": str(cita_actual["id"]),
                "cupo_anterior": anterior_cupo_id,
                "cupo_nuevo": str(cupo_id),
                "actor": str(actor_id),
                "motivo": motivo,
            },
        )

    session.execute(
        text(
            """
            UPDATE expedientes.expedientes
            SET estado = 'TURNO_AGENDADO',
                actualizado_en = CAST(:ahora AS timestamptz),
                version = version + 1
            WHERE id = CAST(:id AS uuid)
            """
        ),
        {
            "id": str(expediente_id),
            "ahora": ahora_utc.isoformat(),
        },
    )
    return {
        "cita_id": str(nueva_cita),
        "cupo_id": str(cupo_id),
        "estado": "TURNO_AGENDADO",
        "reagendada": cita_actual is not None,
        "anterior_cupo_id": anterior_cupo_id,
        "idempotente": False,
    }


class CitaNoActiva(AgendaError):
    pass


class MomentoCancelacionInvalido(AgendaError):
    """`para_estudiante` explica el rechazo sin pedirle una acción de la UAR."""

    def __init__(self, mensaje: str, *, para_estudiante: str | None = None) -> None:
        super().__init__(mensaje)
        self.para_estudiante = para_estudiante or mensaje


MENSAJE_TURNO_INICIADO_ESTUDIANTE = (
    "Tu turno ya comenzó y no se puede cancelar. Si no pudiste asistir, "
    "la UAR registrará la inasistencia y podrás elegir otro turno."
)


def _liberar_cita(
    session: Session, *, expediente_id: str, cita_id: str, ahora_utc: datetime
) -> None:
    """Cancela la cita y devuelve el expediente a LISTO_PARA_RETIRO."""
    session.execute(
        text("UPDATE agenda.citas SET estado = 'CANCELADA' WHERE id = CAST(:id AS uuid)"),
        {"id": str(cita_id)},
    )
    session.execute(
        text(
            """
            UPDATE expedientes.expedientes
            SET estado = 'LISTO_PARA_RETIRO',
                actualizado_en = CAST(:ahora AS timestamptz),
                version = version + 1
            WHERE id = CAST(:id AS uuid)
            """
        ),
        {"id": str(expediente_id), "ahora": ahora_utc.isoformat()},
    )


def cancelar_cita(
    session: Session,
    *,
    expediente_id: str,
    inasistencia: bool = False,
    ahora: datetime | None = None,
) -> dict[str, Any]:
    """Cancela la cita ACTIVA del expediente (anticipada o por inasistencia).

    - Cancelación anticipada: el turno todavía no comienza; el cupo vuelve a
      ofrecerse a otros estudiantes.
    - Inasistencia: el turno ya comenzó y la persona no se presentó.
    En ambos casos el expediente vuelve a LISTO_PARA_RETIRO para reagendar.
    Bloquea expediente y luego cita (mismo orden que reservar_cupo). No hace commit.
    """
    ahora_utc = _to_utc(ahora)
    expediente = session.execute(
        text(
            "SELECT id, estado FROM expedientes.expedientes "
            "WHERE id = CAST(:id AS uuid) FOR UPDATE"
        ),
        {"id": str(expediente_id)},
    ).mappings().first()
    if expediente is None:
        raise ExpedienteNoEncontrado(f"Expediente inexistente: {expediente_id}")
    if expediente["estado"] != "TURNO_AGENDADO":
        raise EstadoExpedienteInvalido("El expediente no tiene un turno agendado")
    cita = session.execute(
        text(
            """
            SELECT c.id, c.cupo_id, cu.inicia_en
            FROM agenda.citas AS c
            JOIN agenda.cupos AS cu ON cu.id = c.cupo_id
            WHERE c.expediente_id = CAST(:e AS uuid) AND c.estado = 'ACTIVA'
            FOR UPDATE OF c
            """
        ),
        {"e": str(expediente_id)},
    ).mappings().first()
    if cita is None:
        raise CitaNoActiva("El expediente no tiene una cita activa")
    comenzo = cita["inicia_en"] <= ahora_utc
    if inasistencia and not comenzo:
        raise MomentoCancelacionInvalido(
            "La inasistencia solo se registra después de la hora del turno"
        )
    if not inasistencia and comenzo:
        raise MomentoCancelacionInvalido(
            "El turno ya comenzó; registre la inasistencia en su lugar",
            para_estudiante=MENSAJE_TURNO_INICIADO_ESTUDIANTE,
        )
    _liberar_cita(
        session, expediente_id=str(expediente_id), cita_id=str(cita["id"]), ahora_utc=ahora_utc
    )
    return {
        "cita_id": str(cita["id"]),
        "cupo_id": str(cita["cupo_id"]),
        "inicia_en": cita["inicia_en"],
        "inasistencia": inasistencia,
    }


def cancelar_citas_por_cierre(
    session: Session,
    *,
    sede_id: str,
    dia: Any,
    ahora: datetime | None = None,
) -> list[dict[str, Any]]:
    """Cancela las citas ACTIVAS de una sede en un día cerrado (hora local de la sede).

    Devuelve los expedientes afectados para notificarlos. No hace commit.
    """
    ahora_utc = _to_utc(ahora)
    afectados = session.execute(
        text(
            """
            SELECT c.expediente_id
            FROM agenda.citas AS c
            JOIN agenda.cupos AS cu ON cu.id = c.cupo_id
            JOIN agenda.sedes AS s ON s.id = cu.sede_id
            WHERE cu.sede_id = CAST(:sede AS uuid) AND c.estado = 'ACTIVA'
              AND CAST(cu.inicia_en AT TIME ZONE s.zona_horaria AS date) = :dia
            ORDER BY c.expediente_id
            """
        ),
        {"sede": str(sede_id), "dia": dia},
    ).scalars().all()
    canceladas: list[dict[str, Any]] = []
    for expediente_id in afectados:
        expediente = session.execute(
            text(
                "SELECT estado FROM expedientes.expedientes "
                "WHERE id = CAST(:id AS uuid) FOR UPDATE"
            ),
            {"id": str(expediente_id)},
        ).first()
        cita = session.execute(
            text(
                """
                SELECT c.id, c.cupo_id
                FROM agenda.citas AS c
                JOIN agenda.cupos AS cu ON cu.id = c.cupo_id
                JOIN agenda.sedes AS s ON s.id = cu.sede_id
                WHERE c.expediente_id = CAST(:e AS uuid) AND c.estado = 'ACTIVA'
                  AND cu.sede_id = CAST(:sede AS uuid)
                  AND CAST(cu.inicia_en AT TIME ZONE s.zona_horaria AS date) = :dia
                FOR UPDATE OF c
                """
            ),
            {"e": str(expediente_id), "sede": str(sede_id), "dia": dia},
        ).mappings().first()
        if expediente is None or cita is None or expediente[0] != "TURNO_AGENDADO":
            continue
        _liberar_cita(
            session, expediente_id=str(expediente_id), cita_id=str(cita["id"]), ahora_utc=ahora_utc
        )
        canceladas.append({"case_id": str(expediente_id), "slot_id": str(cita["cupo_id"])})
    return canceladas


def _dia_habil(session: Session, *, sede_id: str, dia: date) -> bool:
    """Sin calendario vigente ni respaldo para el año, la agenda responde 422."""
    try:
        return es_dia_habil(session, sede_id=sede_id, dia=dia)
    except CalendarioError as exc:
        raise AgendaError(str(exc)) from exc



def contar_citas_en_cierre(session: Session, *, sede_nombre: str, dia: date) -> dict[str, Any]:
    """Vista previa de un cierre: si la sede existe y cuántas citas activas cancelaría."""
    sede = session.execute(
        text("SELECT id FROM agenda.sedes WHERE nombre = :n"), {"n": sede_nombre}
    ).first()
    if sede is None:
        return {"known_site": False, "appointments": 0}
    total = session.execute(
        text(
            """
            SELECT count(*)
            FROM agenda.citas AS c
            JOIN agenda.cupos AS cu ON cu.id = c.cupo_id
            JOIN agenda.sedes AS s ON s.id = cu.sede_id
            JOIN expedientes.expedientes AS e ON e.id = c.expediente_id
            WHERE cu.sede_id = :sede AND c.estado = 'ACTIVA'
              AND e.estado = 'TURNO_AGENDADO'
              AND CAST(cu.inicia_en AT TIME ZONE s.zona_horaria AS date) = :dia
            """
        ),
        {"sede": sede[0], "dia": dia},
    ).scalar_one()
    return {"known_site": True, "appointments": int(total)}
