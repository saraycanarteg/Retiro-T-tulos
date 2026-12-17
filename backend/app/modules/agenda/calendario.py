"""Calendario anual versionado de feriados y cierres (C3).

Cada año puede tener varias versiones (borrador/vigente/reemplazado); solo una
versión vigente por año. Los feriados pueden ser nacionales, traslados, locales
(provincia/cantón) o cierres institucionales de una sede. Los cierres puntuales
de agenda.cierres se siguen consultando además del calendario.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

# Respaldo nacional 2026, con los traslados de la LOSEP reformada (domingo → lunes).
FERIADOS_NACIONALES_2026: tuple[tuple[date, str], ...] = (
    (date(2026, 1, 1), "Año Nuevo"),
    (date(2026, 2, 16), "Carnaval"),
    (date(2026, 2, 17), "Carnaval"),
    (date(2026, 4, 3), "Viernes Santo"),
    (date(2026, 5, 1), "Día del Trabajo"),
    (date(2026, 5, 25), "Batalla de Pichincha (traslado)"),
    (date(2026, 8, 10), "Primer Grito de Independencia"),
    (date(2026, 10, 9), "Independencia de Guayaquil"),
    (date(2026, 11, 2), "Día de los Difuntos"),
    (date(2026, 11, 3), "Independencia de Cuenca"),
    (date(2026, 12, 25), "Navidad"),
)

# Calendario oficial nacional 2027 (Ministerio de Producción, 2025-2030).
FERIADOS_NACIONALES_2027: tuple[tuple[date, str], ...] = (
    (date(2027, 1, 1), "Año Nuevo"),
    (date(2027, 2, 8), "Carnaval"),
    (date(2027, 2, 9), "Carnaval"),
    (date(2027, 3, 26), "Viernes Santo"),
    (date(2027, 4, 30), "Día del Trabajo (traslado)"),
    (date(2027, 5, 24), "Batalla de Pichincha"),
    (date(2027, 8, 9), "Primer Grito de Independencia"),
    (date(2027, 10, 8), "Independencia de Guayaquil"),
    (date(2027, 11, 1), "Día de los Difuntos"),
    (date(2027, 11, 2), "Independencia de Cuenca"),
    (date(2027, 12, 25), "Navidad"),
)

# Años con respaldo integrado. Un año sin respaldo exige publicar su calendario
# antes de abrir cupos: así un feriado nunca queda agendable por omisión.
FERIADOS_NACIONALES_RESPALDO: dict[int, tuple[tuple[date, str], ...]] = {
    2026: FERIADOS_NACIONALES_2026,
    2027: FERIADOS_NACIONALES_2027,
}


def feriados_respaldo(anio: int) -> frozenset[date] | None:
    """Fechas nacionales de respaldo del año, o None si no hay respaldo integrado."""
    filas = FERIADOS_NACIONALES_RESPALDO.get(anio)
    return None if filas is None else frozenset(fecha for fecha, _ in filas)


class CalendarioError(ValueError):
    """Error de negocio del calendario."""


class VersionNoEncontrada(CalendarioError):
    pass


class TransicionCalendarioInvalida(CalendarioError):
    pass


class SedeNoEncontrada(CalendarioError):
    pass


class FechaNoHabilitada(CalendarioError):
    pass


class CalendarioNoDisponible(CalendarioError):
    """No hay versión vigente ni respaldo integrado para el año consultado."""


def feriados_nacionales_2027() -> list[dict[str, Any]]:
    """Filas listas para `crear_version_calendario`."""
    fuente = "Calendario oficial de feriados nacionales 2025-2030 (MIPRO)"
    return [
        {
            "fecha": fecha,
            "tipo": "nacional",
            "ambito": "nacional",
            "motivo": motivo,
            "fuente": fuente,
        }
        for fecha, motivo in FERIADOS_NACIONALES_2027
    ]


def _to_utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise ValueError("La fecha debe incluir zona horaria")
    return value.astimezone(timezone.utc)


def _sede_row(session: Session, sede_id: str) -> Mapping[str, Any]:
    row = session.execute(
        text(
            """
            SELECT id, nombre, provincia, canton, zona_horaria,
                   hora_apertura, hora_cierre
            FROM agenda.sedes
            WHERE id = CAST(:sede_id AS uuid)
            """
        ),
        {"sede_id": str(sede_id)},
    ).mappings().first()
    if row is None:
        raise SedeNoEncontrada(f"Sede inexistente: {sede_id}")
    return row


def validar_horario_cupo(
    sede: Mapping[str, Any] | Any,
    inicia_en: datetime,
    duracion_minutos: int,
) -> tuple[datetime, datetime]:
    """Valida día hábil y horario de atención en la zona horaria de la sede.

    Devuelve (inicio_local, fin_local). Lanza FechaNoHabilitada si el cupo cae
    en fin de semana o fuera de hora_apertura/hora_cierre de la sede.
    """
    if not isinstance(inicia_en, datetime) or inicia_en.tzinfo is None:
        raise ValueError("inicia_en debe ser datetime con zona horaria")
    if not (15 <= int(duracion_minutos) <= 240):
        raise FechaNoHabilitada("Duración de cupo inválida")
    try:
        tz = ZoneInfo(sede["zona_horaria"])
        apertura = sede["hora_apertura"]
        cierre = sede["hora_cierre"]
    except (KeyError, ValueError) as exc:
        raise SedeNoEncontrada("Sede sin zona horaria válida") from exc
    inicio_local = inicia_en.astimezone(tz)
    fin_local = inicio_local + timedelta(minutes=int(duracion_minutos))
    if inicio_local.weekday() >= 5:
        raise FechaNoHabilitada("No se ofrecen turnos en fin de semana")
    if fin_local.date() != inicio_local.date():
        raise FechaNoHabilitada("El turno no puede cruzar la medianoche")
    if isinstance(apertura, str):
        apertura = time.fromisoformat(apertura)
    if isinstance(cierre, str):
        cierre = time.fromisoformat(cierre)
    if inicio_local.time() < apertura or fin_local.time() > cierre:
        raise FechaNoHabilitada("El turno está fuera del horario de atención de la sede")
    return inicio_local, fin_local


def crear_version_calendario(
    session: Session,
    *,
    anio: int,
    fuente: str,
    feriados: Iterable[Mapping[str, Any]],
    creado_por: str | None = None,
) -> str:
    """Crea una versión en borrador con sus feriados; no publica ni hace commit."""
    if not isinstance(anio, int) or not (2020 <= anio <= 2100):
        raise CalendarioError("Año de calendario inválido")
    if not isinstance(fuente, str) or not fuente.strip():
        raise CalendarioError("La fuente del calendario es obligatoria")
    feriados = list(feriados)
    normalizados: list[dict[str, Any]] = []
    for item in feriados:
        fecha = item.get("fecha")
        if not isinstance(fecha, date) or isinstance(fecha, datetime):
            raise CalendarioError("Cada feriado requiere una fecha date")
        if fecha.year != anio:
            raise CalendarioError(
                f"El feriado {fecha.isoformat()} no pertenece al año {anio}"
            )
        tipo = item.get("tipo")
        ambito = item.get("ambito")
        motivo = item.get("motivo")
        fuente_item = item.get("fuente") or fuente
        if not isinstance(motivo, str) or not motivo.strip():
            raise CalendarioError("Cada feriado requiere motivo")
        if tipo not in ("nacional", "traslado", "local", "cierre_institucional"):
            raise CalendarioError(f"Tipo de feriado inválido: {tipo!r}")
        if ambito not in ("nacional", "provincia", "canton", "sede"):
            raise CalendarioError(f"Ámbito de feriado inválido: {ambito!r}")
        normalizados.append(
            {
                "fecha": fecha,
                "tipo": tipo,
                "ambito": ambito,
                "provincia": item.get("provincia"),
                "canton": item.get("canton"),
                "sede_id": item.get("sede_id"),
                "motivo": motivo.strip(),
                "fuente": str(fuente_item).strip(),
            }
        )

    # Serializa la numeración de versiones del mismo año.
    session.execute(
        text("SELECT pg_advisory_xact_lock(:k)"), {"k": 772000 + anio}
    )
    version = session.execute(
        text(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM agenda.calendario_versiones "
            "WHERE anio = :anio"
        ),
        {"anio": anio},
    ).scalar_one()
    version_id = session.execute(
        text(
            """
            INSERT INTO agenda.calendario_versiones
                (anio, version, estado, fuente, creado_por)
            VALUES
                (:anio, :version, 'borrador', :fuente, CAST(:creado_por AS uuid))
            RETURNING id
            """
        ),
        {
            "anio": anio,
            "version": version,
            "fuente": fuente.strip(),
            "creado_por": str(creado_por) if creado_por else None,
        },
    ).scalar_one()

    for item in normalizados:
        session.execute(
            text(
                """
                INSERT INTO agenda.feriados
                    (version_id, fecha, tipo, ambito, provincia, canton,
                     sede_id, motivo, fuente)
                VALUES
                    (CAST(:version_id AS uuid), :fecha, :tipo, :ambito,
                     :provincia, :canton, CAST(:sede_id AS uuid), :motivo, :fuente)
                """
            ),
            {
                "version_id": str(version_id),
                "fecha": item["fecha"],
                "tipo": item["tipo"],
                "ambito": item["ambito"],
                "provincia": item["provincia"],
                "canton": item["canton"],
                "sede_id": str(item["sede_id"]) if item["sede_id"] else None,
                "motivo": item["motivo"],
                "fuente": item["fuente"],
            },
        )
    return str(version_id)


def publicar_version_calendario(
    session: Session,
    *,
    version_id: str,
    publicado_por: str,
    ahora: datetime | None = None,
) -> dict[str, Any]:
    """Publica una versión y degrada la vigente anterior del mismo año."""
    ahora_utc = _to_utc(ahora)
    pre = session.execute(
        text(
            "SELECT anio FROM agenda.calendario_versiones WHERE id = CAST(:id AS uuid)"
        ),
        {"id": str(version_id)},
    ).first()
    if pre is None:
        raise VersionNoEncontrada(f"Versión de calendario inexistente: {version_id}")
    # Mismo lock por año que crear_version_calendario: serializa publicaciones.
    session.execute(
        text("SELECT pg_advisory_xact_lock(:k)"), {"k": 772000 + int(pre[0])}
    )
    row = session.execute(
        text(
            """
            SELECT id, anio, version, estado
            FROM agenda.calendario_versiones
            WHERE id = CAST(:id AS uuid)
            FOR UPDATE
            """
        ),
        {"id": str(version_id)},
    ).mappings().first()
    if row is None:
        raise VersionNoEncontrada(f"Versión de calendario inexistente: {version_id}")
    if row["estado"] == "reemplazado":
        raise TransicionCalendarioInvalida("No se puede publicar una versión reemplazada")
    if row["estado"] == "vigente":
        return {
            "id": str(row["id"]),
            "anio": row["anio"],
            "version": row["version"],
            "estado": "vigente",
        }
    session.execute(
        text(
            """
            UPDATE agenda.calendario_versiones
            SET estado = 'reemplazado'
            WHERE anio = :anio AND estado = 'vigente' AND id <> CAST(:id AS uuid)
            """
        ),
        {"anio": row["anio"], "id": str(version_id)},
    )
    session.execute(
        text(
            """
            UPDATE agenda.calendario_versiones
            SET estado = 'vigente',
                publicado_por = CAST(:actor AS uuid),
                publicado_en = CAST(:ahora AS timestamptz)
            WHERE id = CAST(:id AS uuid)
            """
        ),
        {"id": str(version_id), "actor": str(publicado_por), "ahora": ahora_utc.isoformat()},
    )
    return {
        "id": str(version_id),
        "anio": row["anio"],
        "version": row["version"],
        "estado": "vigente",
    }


def obtener_version_vigente(session: Session, anio: int) -> dict[str, Any] | None:
    row = session.execute(
        text(
            """
            SELECT id, anio, version, estado, fuente, publicado_en
            FROM agenda.calendario_versiones
            WHERE anio = :anio AND estado = 'vigente'
            """
        ),
        {"anio": anio},
    ).mappings().first()
    return dict(row) if row is not None else None


def es_dia_habil(session: Session, *, sede_id: str, dia: date) -> bool:
    """True si el día es laborable para la sede según calendario y cierres.

    - Fin de semana: falso.
    - Cierre puntual en agenda.cierres para (día, sede): falso.
    - Si existe versión vigente del año: consulta feriados nacionales, locales de
      la provincia/cantón de la sede y cierres institucionales de la sede.
    - Si no existe versión vigente: usa el respaldo nacional integrado del año
      (2026 y 2027); sin respaldo lanza CalendarioNoDisponible (fail-closed).
    """
    if not isinstance(dia, date) or isinstance(dia, datetime):
        raise ValueError("dia debe ser date")
    if dia.weekday() >= 5:
        return False
    sede = _sede_row(session, sede_id)
    cierre = session.execute(
        text(
            """
            SELECT 1 FROM agenda.cierres
            WHERE dia = :dia AND sede_id = CAST(:sede AS uuid)
            LIMIT 1
            """
        ),
        {"dia": dia, "sede": str(sede_id)},
    ).first()
    if cierre is not None:
        return False

    version = session.execute(
        text(
            """
            SELECT id FROM agenda.calendario_versiones
            WHERE anio = :anio AND estado = 'vigente'
            """
        ),
        {"anio": dia.year},
    ).first()
    if version is None:
        respaldo = feriados_respaldo(dia.year)
        if respaldo is None:
            raise CalendarioNoDisponible(
                f"No hay calendario de feriados vigente para {dia.year}; "
                "publíquelo antes de ofrecer turnos en ese año"
            )
        return dia not in respaldo

    rows = session.execute(
        text(
            """
            SELECT fecha, tipo, ambito, provincia, canton, sede_id
            FROM agenda.feriados
            WHERE version_id = CAST(:version AS uuid) AND fecha = :dia
            """
        ),
        {"version": str(version[0]), "dia": dia},
    ).mappings().all()
    for f in rows:
        if f["ambito"] == "nacional":
            return False
        if (
            f["ambito"] == "provincia"
            and f["provincia"]
            and f["provincia"] == sede["provincia"]
        ):
            return False
        if (
            f["ambito"] == "canton"
            and f["provincia"]
            and f["canton"]
            and f["provincia"] == sede["provincia"]
            and f["canton"] == sede["canton"]
        ):
            return False
        if f["ambito"] == "sede" and str(f["sede_id"]) == str(sede["id"]):
            return False
    return True


def listar_versiones_calendario(session: Session) -> list[dict[str, Any]]:
    """Versiones (borrador/vigente/reemplazado) con su número de feriados."""
    rows = session.execute(
        text(
            """
            SELECT v.id, v.anio, v.version, v.estado, v.fuente, v.creado_en,
                   v.publicado_en, COUNT(f.id) AS feriados
            FROM agenda.calendario_versiones v
            LEFT JOIN agenda.feriados f ON f.version_id = v.id
            GROUP BY v.id
            ORDER BY v.anio DESC, v.version DESC
            """
        )
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "anio": r["anio"],
            "version": r["version"],
            "estado": r["estado"],
            "fuente": r["fuente"],
            "feriados": int(r["feriados"]),
            "creado_en": r["creado_en"].isoformat() if r["creado_en"] else None,
            "publicado_en": r["publicado_en"].isoformat() if r["publicado_en"] else None,
        }
        for r in rows
    ]


def listar_feriados_vigentes(session: Session, anio: int) -> list[dict[str, Any]]:
    rows = session.execute(
        text(
            """
            SELECT f.fecha, f.tipo, f.ambito, f.provincia, f.canton, f.sede_id,
                   f.motivo, f.fuente
            FROM agenda.calendario_versiones v
            JOIN agenda.feriados f ON f.version_id = v.id
            WHERE v.anio = :anio AND v.estado = 'vigente'
            ORDER BY f.fecha, f.tipo, f.ambito
            """
        ),
        {"anio": anio},
    ).mappings().all()
    return [dict(r) for r in rows]
