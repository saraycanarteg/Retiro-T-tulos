"""Pruebas de sesiones locales con token hash (C2)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.identidad.sessions import (
    create_session,
    hash_token,
    resolve_session,
    revoke_all_user_sessions,
    revoke_session,
)


def _user(engine, username="sesion_user", activo=True):
    with engine.begin() as conn:
        return str(
            conn.execute(
                text(
                    "INSERT INTO identidad.usuarios (usuario, nombre_visible, activo) "
                    "VALUES (:u, :u, :a) RETURNING id"
                ),
                {"u": username, "a": activo},
            ).scalar_one()
        )


def test_sesion_guarda_solo_hash_y_resuelve_vigente(db_engine):
    uid = _user(db_engine)
    ahora = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
    with Session(db_engine) as session:
        token, sesion_id = create_session(session, uid, now=ahora)
        session.commit()

        assert token not in (sesion_id,)
        stored = session.execute(
            text("SELECT token_hash FROM identidad.sesiones WHERE id = CAST(:id AS uuid)"),
            {"id": sesion_id},
        ).scalar_one()
        assert stored == hash_token(token)
        assert stored != token

        assert resolve_session(session, token, now=ahora) == uid
        assert resolve_session(session, "token-invalido", now=ahora) is None
        # Vencida exactamente en el borde: expira_en > ahora es falso.
        assert resolve_session(session, token, now=ahora + timedelta(hours=8)) is None
        assert resolve_session(session, token, now=ahora + timedelta(hours=7, minutes=59)) == uid


def test_revocar_sesion_y_usuario_inactivo(db_engine):
    uid = _user(db_engine)
    ahora = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
    with Session(db_engine) as session:
        token, _ = create_session(session, uid, now=ahora)
        session.commit()
        assert revoke_session(session, token, now=ahora + timedelta(minutes=5)) is True
        session.commit()
        assert resolve_session(session, token, now=ahora + timedelta(minutes=10)) is None
        assert revoke_session(session, token, now=ahora + timedelta(minutes=10)) is False

    uid2 = _user(db_engine, "sesion_user_2")
    with Session(db_engine) as session:
        token2, _ = create_session(session, uid2, now=ahora)
        session.commit()
        assert revoke_all_user_sessions(session, uid2, now=ahora + timedelta(minutes=1)) == 1
        session.commit()
        assert resolve_session(session, token2, now=ahora + timedelta(minutes=2)) is None

    uid3 = _user(db_engine, "sesion_inactivo", activo=False)
    with Session(db_engine) as session:
        token3, _ = create_session(session, uid3, now=ahora)
        session.commit()
        assert resolve_session(session, token3, now=ahora + timedelta(minutes=1)) is None
