"""Cupos sintéticos de la sede de Sangolquí para la demostración."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from .calendario import es_dia_habil, validar_horario_cupo, FechaNoHabilitada
from .reservas import crear_cupo

ECUADOR = ZoneInfo("America/Guayaquil")
DEMO_SITE = "Sangolquí"
DEMO_END = date(2027, 1, 31)
DURATION = 60


def seed_demo_slots(session: Session, *, now: datetime | None = None) -> int:
    """Publica solo cupos futuros libres hasta enero de 2027, sin alterar los existentes."""
    now = now or datetime.now(ECUADOR)
    if now.tzinfo is None:
        raise ValueError("La fecha actual debe incluir zona horaria")
    now = now.astimezone(ECUADOR)
    if now.date() > DEMO_END:
        return 0

    session.execute(text(
        "INSERT INTO agenda.sedes (nombre, provincia, canton, zona_horaria, hora_apertura, hora_cierre) "
        "VALUES (:name, 'Pichincha', 'Rumiñahui', 'America/Guayaquil', TIME '07:00', TIME '16:00') "
        "ON CONFLICT (nombre) DO NOTHING"
    ), {"name": DEMO_SITE})
    site = session.execute(text(
        "SELECT id, zona_horaria, hora_apertura, hora_cierre FROM agenda.sedes WHERE nombre = :name"
    ), {"name": DEMO_SITE}).mappings().one()
    site_id = str(site["id"])
    # No se solapan cupos ya publicados, incluidos los creados manualmente.
    existing = session.execute(text(
        "SELECT id, inicia_en, duracion_minutos FROM agenda.cupos WHERE sede_id = CAST(:id AS uuid)"
    ), {"id": site_id}).mappings().all()
    intervals = [(row["inicia_en"], row["inicia_en"] + timedelta(minutes=row["duracion_minutos"]))
                 for row in existing]
    ids = {row["id"] for row in existing}
    created = 0
    day = now.date()
    while day <= DEMO_END:
        if es_dia_habil(session, sede_id=site_id, dia=day):
            for hour in range(7, 16):
                start = datetime.combine(day, time(hour), tzinfo=ECUADOR)
                end = start + timedelta(minutes=DURATION)
                slot_id = f"demo-sangolqui-{day:%Y%m%d}-{hour:02d}00"
                if start <= now or slot_id in ids or any(start < b and end > a for a, b in intervals):
                    continue
                try:
                    validar_horario_cupo(site, start, DURATION)
                except FechaNoHabilitada:
                    # Conserva el horario configurado previamente por la UAR.
                    continue
                crear_cupo(session, cupo_id=slot_id, sede_id=site_id, inicia_en=start,
                           duracion_minutos=DURATION)
                intervals.append((start, end))
                ids.add(slot_id)
                created += 1
        day += timedelta(days=1)
    return created
