"""Bitácora append-only con cadena de hashes SHA-256.

Cada evento se encadena al anterior dentro de una transacción serializada con
`pg_advisory_xact_lock`. El cuerpo canónico usa JSON con claves ordenadas y sin
espacios; la fórmula es:

    event_hash = SHA-256( prev_hash + ":" + canonical_json(cuerpo) )

El servicio no decide permisos: el llamador debe pasar un actor ya autenticado
(actor_id/actor_rol) y datos sin PII ni secretos. `espe_app` solo tiene SELECT e
INSERT sobre auditoria.eventos; los privilegios se aprovisionan con
`app.db.roles`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

GENESIS_HASH = "0" * 64
# Clave fija para pg_advisory_xact_lock: serializa los append de la cadena.
AUDIT_LOCK_KEY = 0x45535045  # "ESPE"
ROLES_ACTOR = ("estudiante", "director", "uar", "senescyt", "sistema")
TIPOS_ACTOR_VALIDOS = ROLES_ACTOR


@dataclass(frozen=True)
class VerificationResult:
    valid: bool
    total: int
    broken_seq: int | None = None
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "total": self.total,
            "broken_seq": self.broken_seq,
            "reason": self.reason,
        }


def canonical_json(value: Any) -> str:
    """Serialización determinista para los datos de auditoría.

    Los llamadores deben pasar solo tipos JSON nativos (str, int, bool, None,
    list, dict); no fechas, UUID ni binarios. Se prohíben NaN/Infinity.
    """
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("La fecha de auditoría debe incluir zona horaria")
    return value.astimezone(timezone.utc)


def _format_ts(value: datetime) -> str:
    return _to_utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_uuid(value: UUID | str, field_name: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"{field_name} debe ser un UUID válido") from exc


def _body(
    *,
    seq: int,
    event_id: UUID | str,
    expediente_id: UUID | str | None,
    tipo: str,
    actor_id: str,
    actor_rol: str,
    correlacion_id: UUID | str | None,
    datos: dict[str, Any],
    ocurrido_en: datetime,
    prev_hash: str,
) -> dict[str, Any]:
    return {
        "seq": seq,
        "event_id": _canonical_uuid(event_id, "event_id"),
        "expediente_id": (
            _canonical_uuid(expediente_id, "expediente_id")
            if expediente_id is not None
            else None
        ),
        "tipo": tipo,
        "actor_id": actor_id,
        "actor_rol": actor_rol,
        "correlacion_id": (
            _canonical_uuid(correlacion_id, "correlacion_id")
            if correlacion_id is not None
            else None
        ),
        "datos": datos,
        "ocurrido_en": _format_ts(ocurrido_en),
        "prev_hash": prev_hash,
    }


def compute_event_hash(body: dict[str, Any], prev_hash: str) -> str:
    material = f"{prev_hash}:{canonical_json(body)}".encode("utf-8")
    return sha256(material).hexdigest()


def append_event(
    session: Session,
    *,
    tipo: str,
    actor_id: str,
    actor_rol: str,
    expediente_id: UUID | str | None = None,
    correlacion_id: UUID | str | None = None,
    datos: dict[str, Any] | None = None,
    ocurrido_en: datetime | None = None,
    event_id: UUID | str | None = None,
) -> dict[str, Any]:
    """Añade un evento a la cadena dentro de la sesión/transacción actual.

    No hace commit; el llamador controla la transacción (idealmente la misma
    transacción que la operación de negocio que el evento describe).
    """
    if not isinstance(tipo, str) or not tipo.strip():
        raise ValueError("tipo de evento obligatorio")
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("actor_id obligatorio")
    if actor_rol not in ROLES_ACTOR:
        raise ValueError(f"actor_rol inválido: {actor_rol!r}")
    datos = {} if datos is None else datos
    if not isinstance(datos, dict):
        raise ValueError("datos debe ser un objeto JSON")
    if ocurrido_en is None:
        ocurrido_en = datetime.now(timezone.utc)
    ocurrido_en = _to_utc(ocurrido_en)
    event_uuid = UUID(str(event_id)) if event_id is not None else uuid4()

    # Serializa append concurrentes; el lock se libera al terminar la transacción.
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": AUDIT_LOCK_KEY})
    last = session.execute(
        text("SELECT event_hash FROM auditoria.eventos ORDER BY seq DESC LIMIT 1")
    ).first()
    prev_hash = last[0] if last is not None else GENESIS_HASH
    seq = session.execute(
        text(
            "SELECT nextval(pg_get_serial_sequence('auditoria.eventos', 'seq'))"
        )
    ).scalar_one()

    body = _body(
        seq=seq,
        event_id=event_uuid,
        expediente_id=expediente_id,
        tipo=tipo,
        actor_id=actor_id,
        actor_rol=actor_rol,
        correlacion_id=correlacion_id,
        datos=datos,
        ocurrido_en=ocurrido_en,
        prev_hash=prev_hash,
    )
    event_hash = compute_event_hash(body, prev_hash)

    session.execute(
        text(
            """
            INSERT INTO auditoria.eventos
                (seq, event_id, expediente_id, tipo, actor_id, actor_rol,
                 correlacion_id, datos, ocurrido_en, prev_hash, event_hash)
            VALUES
                (:seq, CAST(:event_id AS uuid), CAST(:expediente_id AS uuid), :tipo,
                 :actor_id, :actor_rol, CAST(:correlacion_id AS uuid),
                 CAST(:datos AS jsonb), CAST(:ocurrido_en AS timestamptz),
                 :prev_hash, :event_hash)
            """
        ),
        {
            "seq": seq,
            "event_id": body["event_id"],
            "expediente_id": body["expediente_id"],
            "tipo": tipo,
            "actor_id": actor_id,
            "actor_rol": actor_rol,
            "correlacion_id": body["correlacion_id"],
            "datos": canonical_json(datos),
            "ocurrido_en": body["ocurrido_en"],
            "prev_hash": prev_hash,
            "event_hash": event_hash,
        },
    )
    return {**body, "event_hash": event_hash}


def verify_audit_chain(session: Session) -> VerificationResult:
    """Recorre la cadena por `seq` y comprueba enlace y hash de cada evento."""
    rows = session.execute(
        text(
            """
            SELECT seq, event_id, expediente_id, tipo, actor_id, actor_rol,
                   correlacion_id, datos, ocurrido_en, prev_hash, event_hash
            FROM auditoria.eventos
            ORDER BY seq ASC
            """
        )
    ).mappings().all()

    prev_hash = GENESIS_HASH
    for row in rows:
        seq = int(row["seq"])
        if row["prev_hash"] != prev_hash:
            return VerificationResult(
                valid=False,
                total=len(rows),
                broken_seq=seq,
                reason="prev_hash no coincide con el evento anterior",
            )
        body = _body(
            seq=seq,
            event_id=row["event_id"],
            expediente_id=row["expediente_id"],
            tipo=row["tipo"],
            actor_id=row["actor_id"],
            actor_rol=row["actor_rol"],
            correlacion_id=row["correlacion_id"],
            datos=row["datos"],
            ocurrido_en=row["ocurrido_en"],
            prev_hash=row["prev_hash"],
        )
        expected = compute_event_hash(body, prev_hash)
        if row["event_hash"] != expected:
            return VerificationResult(
                valid=False,
                total=len(rows),
                broken_seq=seq,
                reason="event_hash no coincide con el contenido almacenado",
            )
        prev_hash = row["event_hash"]

    return VerificationResult(valid=True, total=len(rows))
