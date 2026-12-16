"""Sesiones locales con token opaco y hash SHA-256 en base de datos (C2/C6).

El token en claro solo se entrega al cliente (cookie HttpOnly/Secure o Bearer);
en `identidad.sesiones` se guarda únicamente su SHA-256. La expiración y
revocación se evalúan siempre en servidor.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.orm import Session

DEFAULT_TTL = timedelta(hours=8)
TOKEN_BYTES = 32


def hash_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("La fecha de sesión debe incluir zona horaria")
    return value.astimezone(timezone.utc)


def create_session(
    session: Session,
    usuario_id: str,
    *,
    ttl: timedelta = DEFAULT_TTL,
    now: datetime | None = None,
) -> tuple[str, str]:
    """Crea una sesión y retorna (token_en_claro, sesion_id).

    No hace commit; el llamador controla la transacción. El token en claro no se
    persiste ni debe registrarse en logs/auditoría.
    """
    if ttl <= timedelta(0):
        raise ValueError("La vigencia de la sesión debe ser positiva")
    now_utc = _to_utc(now or datetime.now(timezone.utc))
    token = secrets.token_urlsafe(TOKEN_BYTES)
    expires = now_utc + ttl
    session_id = session.execute(
        text(
            """
            INSERT INTO identidad.sesiones
                (usuario_id, token_hash, creado_en, expira_en)
            VALUES
                (CAST(:uid AS uuid), :token_hash,
                 CAST(:creado AS timestamptz), CAST(:expira AS timestamptz))
            RETURNING id
            """
        ),
        {
            "uid": str(usuario_id),
            "token_hash": hash_token(token),
            "creado": now_utc.isoformat(),
            "expira": expires.isoformat(),
        },
    ).scalar_one()
    return token, str(session_id)


def resolve_session(
    session: Session,
    token: str,
    *,
    now: datetime | None = None,
) -> str | None:
    """Devuelve el usuario_id de una sesión vigente y activa, o None."""
    if not token:
        return None
    now_utc = _to_utc(now or datetime.now(timezone.utc))
    row = session.execute(
        text(
            """
            SELECT s.usuario_id
            FROM identidad.sesiones AS s
            JOIN identidad.usuarios AS u ON u.id = s.usuario_id
            WHERE s.token_hash = :token_hash
              AND s.revocada_en IS NULL
              AND s.expira_en > CAST(:ahora AS timestamptz)
              AND u.activo IS TRUE
            """
        ),
        {"token_hash": hash_token(token), "ahora": now_utc.isoformat()},
    ).first()
    return str(row[0]) if row is not None else None


def revoke_session(
    session: Session,
    token: str,
    *,
    now: datetime | None = None,
) -> bool:
    """Revoca una sesión por token; True si había una sesión activa que revocar."""
    if not token:
        return False
    now_utc = _to_utc(now or datetime.now(timezone.utc))
    result = session.execute(
        text(
            """
            UPDATE identidad.sesiones
            SET revocada_en = CAST(:ahora AS timestamptz)
            WHERE token_hash = :token_hash AND revocada_en IS NULL
            """
        ),
        {"token_hash": hash_token(token), "ahora": now_utc.isoformat()},
    )
    return result.rowcount > 0


def revoke_all_user_sessions(session: Session, usuario_id: str, *, now: datetime | None = None) -> int:
    """Revoca todas las sesiones activas de un usuario (cambio de contraseña/baja)."""
    now_utc = _to_utc(now or datetime.now(timezone.utc))
    result = session.execute(
        text(
            """
            UPDATE identidad.sesiones
            SET revocada_en = CAST(:ahora AS timestamptz)
            WHERE usuario_id = CAST(:uid AS uuid) AND revocada_en IS NULL
            """
        ),
        {"uid": str(usuario_id), "ahora": now_utc.isoformat()},
    )
    return result.rowcount
