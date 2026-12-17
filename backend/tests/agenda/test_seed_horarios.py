"""Prueba del seed de horarios sobre PostgreSQL desechable."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.agenda import seed_demo

ECUADOR = ZoneInfo("America/Guayaquil")


def test_seed_horarios_respeta_feriados_cierres_y_no_duplica(db_engine, monkeypatch):
    monkeypatch.setattr(seed_demo, "DEMO_END", date(2027, 1, 4))
    now = datetime(2026, 12, 31, 14, 30, tzinfo=ECUADOR)
    with Session(db_engine) as session, session.begin():
        site = session.execute(text(
            "INSERT INTO agenda.sedes (nombre, provincia, canton) "
            "VALUES ('Sangolquí', 'Pichincha', 'Rumiñahui') RETURNING id"
        )).scalar_one()
        session.execute(text(
            "INSERT INTO agenda.cierres (dia, sede_id, motivo) VALUES ('2027-01-04', :id, 'Prueba')"
        ), {"id": site})
        assert seed_demo.seed_demo_slots(session, now=now) == 1
        assert seed_demo.seed_demo_slots(session, now=now) == 0
        rows = session.execute(text(
            "SELECT inicia_en, duracion_minutos FROM agenda.cupos ORDER BY inicia_en"
        )).all()
        assert len(rows) == 1
        assert rows[0][0].astimezone(ECUADOR) == datetime(2026, 12, 31, 15, 0, tzinfo=ECUADOR)
        assert rows[0][1] == 60


def test_seed_horarios_ultima_semana_y_limite(db_engine):
    now = datetime(2027, 1, 28, 6, 30, tzinfo=ECUADOR)
    with Session(db_engine) as session, session.begin():
        assert seed_demo.seed_demo_slots(session, now=now) == 18
        rows = session.execute(text("SELECT inicia_en FROM agenda.cupos ORDER BY inicia_en")).scalars().all()
        assert rows[0].astimezone(ECUADOR).hour == 7
        assert rows[-1].astimezone(ECUADOR) == datetime(2027, 1, 29, 15, 0, tzinfo=ECUADOR)
        assert seed_demo.seed_demo_slots(session, now=datetime(2027, 2, 1, tzinfo=ECUADOR)) == 0
