"""Backend PostgreSQL de la API (C6): Store + auth/sesiones + RBAC + auditoría + agenda.

Se activa pasando `database_url` a `create_app`. Mantiene las mismas rutas,
estados y formas de respuesta que el backend en memoria; añade /auth/login,
/auth/logout y /auth/me, y registra cada operación en la bitácora encadenada
dentro de la misma transacción.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .modules.agenda.reservas import (
    AgendaError,
    CupoNoDisponible,
    EstadoExpedienteInvalido,
    ExpedienteNoEncontrado,
    MotivoRequerido,
    crear_cupo,
    listar_cupos_disponibles,
    reservar_cupo,
)
from .modules.auditoria.service import append_event, verify_audit_chain
from .modules.identidad.authz import (
    ROLES,
    Accion,
    Actor,
    PermisoDenegado,
    autorizar,
)
from .modules.identidad.passwords import verify_password
from .modules.identidad.sessions import (
    DEFAULT_TTL,
    create_session,
    resolve_session,
    revoke_session,
)

COOKIE_NAME = "sesion"
ROLE_ORDER_SQL = (
    "CASE rol WHEN 'estudiante' THEN 1 WHEN 'director' THEN 2 "
    "WHEN 'uar' THEN 3 WHEN 'senescyt' THEN 4 ELSE 9 END"
)


class PostgresBackend:
    kind = "postgres"

    def __init__(self, database_url: str):
        self.engine = create_engine(database_url, future=True, pool_pre_ping=True)
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False, class_=Session
        )
        self.demo_auth_enabled = os.getenv("ESPE_ALLOW_DEMO_AUTH", "1") != "0"

    def close(self) -> None:
        self.engine.dispose()

    # ------------------------------------------------------------------ auth
    @staticmethod
    def _token(request: Request) -> str | None:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
            if token:
                return token
        cookie = request.cookies.get(COOKIE_NAME)
        return cookie or None

    @staticmethod
    def _actor_uuid(actor: Actor) -> str:
        try:
            return str(UUID(str(actor.id)))
        except (ValueError, AttributeError) as exc:
            raise HTTPException(401, "Identidad de usuario inválida") from exc

    def _role_for_user(self, session: Session, user_id: str) -> str:
        role = session.execute(
            text(
                f"SELECT rol FROM identidad.roles_asignados "
                f"WHERE usuario_id = CAST(:uid AS uuid) ORDER BY {ROLE_ORDER_SQL} LIMIT 1"
            ),
            {"uid": str(user_id)},
        ).scalar_one_or_none()
        if role is None:
            raise HTTPException(403, "Usuario sin rol asignado")
        return role

    def authenticate(self, request: Request) -> Actor:
        token = self._token(request)
        if token is not None:
            with self.Session() as session:
                user_id = resolve_session(session, token)
                if user_id is None:
                    raise HTTPException(401, "Sesión inválida o expirada")
                role = self._role_for_user(session, user_id)
                return Actor(id=user_id, rol=role)
        if self.demo_auth_enabled:
            raw_user = request.headers.get("x-demo-user")
            raw_role = request.headers.get("x-demo-role")
            if raw_user and raw_role:
                if raw_role not in ROLES:
                    raise HTTPException(422, "Cabeceras de demostración inválidas")
                with self.Session() as session:
                    try:
                        uid = str(UUID(raw_user))
                        row = session.execute(
                            text(
                                "SELECT id FROM identidad.usuarios "
                                "WHERE id = CAST(:u AS uuid) AND activo IS TRUE"
                            ),
                            {"u": uid},
                        ).first()
                    except ValueError:
                        row = session.execute(
                            text(
                                "SELECT id FROM identidad.usuarios "
                                "WHERE usuario = :u AND activo IS TRUE"
                            ),
                            {"u": raw_user},
                        ).first()
                    if row is None:
                        raise HTTPException(401, "Usuario de demostración inexistente")
                    uid = str(row[0])
                    assigned = session.execute(
                        text(
                            "SELECT 1 FROM identidad.roles_asignados "
                            "WHERE usuario_id = CAST(:u AS uuid) AND rol = :r"
                        ),
                        {"u": uid, "r": raw_role},
                    ).first()
                    if assigned is None:
                        raise HTTPException(403, "Rol no asignado al usuario")
                    return Actor(id=uid, rol=raw_role)
        raise HTTPException(401, "Autenticación requerida")

    def login(self, usuario: str, password: str) -> dict[str, Any]:
        with self.Session() as session:
            row = session.execute(
                text(
                    "SELECT id, usuario, password_hash, activo "
                    "FROM identidad.usuarios WHERE usuario = :u OR correo = :u"
                ),
                {"u": usuario},
            ).mappings().first()
            if (
                row is None
                or not row["activo"]
                or not row["password_hash"]
                or not verify_password(row["password_hash"], password)
            ):
                raise HTTPException(401, "Credenciales inválidas")
            uid = str(row["id"])
            role = self._role_for_user(session, uid)
            token, _ = create_session(session, uid)
            append_event(
                session,
                tipo="inicio_sesion",
                actor_id=uid,
                actor_rol=role,
                datos={"usuario": row["usuario"]},
            )
            session.commit()
            return {
                "usuario": row["usuario"],
                "rol": role,
                "token": token,
                "expires_in": int(DEFAULT_TTL.total_seconds()),
            }

    def logout(self, request: Request) -> dict[str, Any]:
        token = self._token(request)
        if token:
            with self.Session() as session:
                revoke_session(session, token)
                session.commit()
        return {"ok": True}

    def me(self, actor: Actor) -> dict[str, Any]:
        return {"id": actor.id, "rol": actor.rol}

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _authorize(actor: Actor, accion: Accion) -> None:
        try:
            autorizar(actor, accion)
        except PermisoDenegado as exc:
            raise HTTPException(403, "Rol no autorizado") from exc

    @staticmethod
    def _authorize_case(actor: Actor, accion: Accion, case_row: Any) -> None:
        es_propietario = str(case_row["estudiante_id"]) == actor.id
        try:
            autorizar(actor, accion, es_propietario=es_propietario)
        except PermisoDenegado as exc:
            if actor.rol == "estudiante":
                # Anti-enumeración: expediente ajeno se comporta como inexistente.
                raise HTTPException(404, "Expediente inexistente") from exc
            raise HTTPException(403, "Rol no autorizado") from exc

    @staticmethod
    def _parse_uuid(value: str, detail: str = "Expediente inexistente") -> str:
        try:
            return str(UUID(str(value)))
        except (ValueError, AttributeError) as exc:
            raise HTTPException(404, detail) from exc

    def _load_case(
        self, session: Session, case_id: str, *, for_update: bool = False
    ) -> Any:
        cid = self._parse_uuid(case_id)
        suffix = " FOR UPDATE OF e" if for_update else ""
        row = session.execute(
            text(
                "SELECT e.id, e.estudiante_id, e.carrera_id, e.estado, e.motivo, "
                "       e.version, c.nombre AS career "
                "FROM expedientes.expedientes AS e "
                "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
                "WHERE e.id = CAST(:id AS uuid)" + suffix
            ),
            {"id": cid},
        ).mappings().first()
        if row is None:
            raise HTTPException(404, "Expediente inexistente")
        return row

    def _get_or_create_career(self, session: Session, nombre: str) -> str:
        return str(
            session.execute(
                text(
                    "INSERT INTO expedientes.carreras (nombre) VALUES (:n) "
                    "ON CONFLICT (nombre) DO UPDATE SET nombre = EXCLUDED.nombre "
                    "RETURNING id"
                ),
                {"n": nombre},
            ).scalar_one()
        )

    def _get_or_create_sede(self, session: Session, site: str) -> str:
        return str(
            session.execute(
                text(
                    "INSERT INTO agenda.sedes (nombre) VALUES (:n) "
                    "ON CONFLICT (nombre) DO UPDATE SET nombre = EXCLUDED.nombre "
                    "RETURNING id"
                ),
                {"n": site},
            ).scalar_one()
        )

    def _active_appointment(self, session: Session, case_id: str) -> str | None:
        row = session.execute(
            text(
                "SELECT cupo_id FROM agenda.citas "
                "WHERE expediente_id = CAST(:e AS uuid) AND estado = 'ACTIVA' LIMIT 1"
            ),
            {"e": case_id},
        ).first()
        return str(row[0]) if row is not None else None

    def _documents(self, session: Session, case_id: str) -> list[dict[str, Any]]:
        rows = session.execute(
            text(
                "SELECT id, tipo, sha256 FROM expedientes.documentos "
                "WHERE expediente_id = CAST(:e AS uuid) "
                "ORDER BY creado_en, version, id"
            ),
            {"e": case_id},
        ).mappings().all()
        return [
            {"id": str(r["id"]), "kind": r["tipo"], "sha256": r["sha256"]}
            for r in rows
        ]

    def _history(self, session: Session, case_id: str) -> list[dict[str, Any]]:
        rows = session.execute(
            text(
                "SELECT actor_id, tipo, ocurrido_en, datos FROM auditoria.eventos "
                "WHERE expediente_id = CAST(:e AS uuid) ORDER BY seq"
            ),
            {"e": case_id},
        ).mappings().all()
        history: list[dict[str, Any]] = []
        for r in rows:
            item: dict[str, Any] = {
                "actor": r["actor_id"],
                "action": r["tipo"],
                "at": r["ocurrido_en"].isoformat() if r["ocurrido_en"] else None,
            }
            if isinstance(r["datos"], dict):
                item.update(r["datos"])
            history.append(item)
        return history

    def _delivery_info(
        self, session: Session, case_id: str
    ) -> tuple[str | None, dict[str, Any] | None]:
        row = session.execute(
            text(
                "SELECT e.receptor, d.id, d.sha256, d.nombre_archivo, d.media_type "
                "FROM expedientes.entregas AS e "
                "LEFT JOIN expedientes.documentos AS d "
                "       ON d.id = e.certificado_documento_id "
                "WHERE e.expediente_id = CAST(:e AS uuid)"
            ),
            {"e": case_id},
        ).mappings().first()
        if row is None:
            return None, None
        certificate = None
        if row["id"] is not None:
            certificate = {
                "id": str(row["id"]),
                "kind": "constancia_entrega",
                "sha256": row["sha256"],
                "file_name": row["nombre_archivo"],
                "media_type": row["media_type"],
            }
        return row["receptor"], certificate

    def _case_view(self, session: Session, row: Any, actor_role: str) -> dict[str, Any]:
        cid = str(row["id"])
        result: dict[str, Any] = {
            "id": cid,
            "career": row["career"],
            "state": row["estado"],
            "reason": row["motivo"] or "",
            "appointment": self._active_appointment(session, cid),
        }
        if actor_role == "uar":
            recipient, certificate = self._delivery_info(session, cid)
            result.update(
                student=str(row["estudiante_id"]),
                documents=self._documents(session, cid),
                history=self._history(session, cid),
                recipient=recipient,
                delivery_certificate=certificate,
            )
        return result

    # ------------------------------------------------------------- operations
    def health(self) -> dict[str, Any]:
        try:
            with self.Session() as session:
                session.execute(text("SELECT 1"))
            return {"status": "ok", "mode": "postgres"}
        except Exception as exc:
            raise HTTPException(503, "Base de datos no disponible") from exc

    def create_case(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.CREAR_SOLICITUD)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            career_id = self._get_or_create_career(session, data.career.strip())
            case_id = str(
                session.execute(
                    text(
                        "INSERT INTO expedientes.expedientes (estudiante_id, carrera_id) "
                        "VALUES (CAST(:s AS uuid), CAST(:c AS uuid)) RETURNING id"
                    ),
                    {"s": uid, "c": career_id},
                ).scalar_one()
            )
            append_event(
                session,
                tipo="solicitud",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=case_id,
                datos={"carrera": data.career.strip()},
            )
            session.commit()
            row = self._load_case(session, case_id)
            return self._case_view(session, row, actor.rol)

    def get_case(self, actor: Actor, case_id: str) -> dict[str, Any]:
        with self.Session() as session:
            row = self._load_case(session, case_id)
            self._authorize_case(actor, Accion.VER_EXPEDIENTE, row)
            return self._case_view(session, row, actor.rol)

    def review(self, actor: Actor, case_id: str, stage: str, data: Any) -> dict[str, Any]:
        action = (
            Accion.REVISAR_CURRICULAR if stage == "curricular" else Accion.REVISAR_UAR
        )
        self._authorize(actor, action)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            expected = (
                "SOLICITADO" if stage == "curricular" else "CURRICULO_APROBADO"
            )
            if row["estado"] != expected:
                raise HTTPException(409, "Transición inválida")
            if not data.approved and not data.reason.strip():
                raise HTTPException(422, "Indique el impedimento")
            new_state = (
                ("CURRICULO_APROBADO" if stage == "curricular" else "EN_LEGALIZACION")
                if data.approved
                else "DETENIDO"
            )
            cid = str(row["id"])
            session.execute(
                text(
                    "UPDATE expedientes.expedientes "
                    "SET estado = :s, motivo = :m, actualizado_en = now(), "
                    "    version = version + 1 "
                    "WHERE id = CAST(:id AS uuid)"
                ),
                {"s": new_state, "m": data.reason, "id": cid},
            )
            session.execute(
                text(
                    "INSERT INTO expedientes.revisiones "
                    "(expediente_id, etapa, actor_id, aprobado, motivo) "
                    "VALUES (CAST(:e AS uuid), :etapa, CAST(:a AS uuid), :ok, :motivo)"
                ),
                {
                    "e": cid,
                    "etapa": stage,
                    "a": uid,
                    "ok": bool(data.approved),
                    "motivo": data.reason,
                },
            )
            append_event(
                session,
                tipo=stage,
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={"approved": bool(data.approved), "reason": data.reason},
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def upload_document(self, actor: Actor, case_id: str, data: Any) -> dict[str, Any]:
        # Reglas de carga: UAR no deposita resoluciones; SENESCYT solo resoluciones.
        if actor.rol == "uar":
            self._authorize(actor, Accion.SUBIR_DOCUMENTO)
            if data.kind == "resolucion":
                raise HTTPException(403, "Tipo de documento no autorizado")
        elif actor.rol == "senescyt":
            self._authorize(actor, Accion.DEPOSITAR_RESOLUCION)
            if data.kind != "resolucion":
                raise HTTPException(403, "Tipo de documento no autorizado")
        else:
            raise HTTPException(403, "Carga no autorizada")

        uid = self._actor_uuid(actor)
        content = data.content.encode("utf-8")
        digest = sha256(content).hexdigest()
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            if row["estado"] != "EN_LEGALIZACION":
                raise HTTPException(409, "Estado no habilitado")
            cid = str(row["id"])
            if data.kind == "resolucion" and digest != data.expected_hash:
                raise HTTPException(422, "Hash no coincide")
            duplicate = session.execute(
                text(
                    "SELECT 1 FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) AND tipo = :t "
                    "  AND sha256 = :h LIMIT 1"
                ),
                {"e": cid, "t": data.kind, "h": digest},
            ).first()
            if duplicate is not None:
                raise HTTPException(409, "Documento duplicado")
            version = session.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) AND tipo = :t"
                ),
                {"e": cid, "t": data.kind},
            ).scalar_one()
            doc = session.execute(
                text(
                    "INSERT INTO expedientes.documentos "
                    "(expediente_id, tipo, version, sha256, emisor_rol, emisor_id, "
                    " estado_verificacion) "
                    "VALUES (CAST(:e AS uuid), :t, :v, :h, :rol, :actor, :estado) "
                    "RETURNING id"
                ),
                {
                    "e": cid,
                    "t": data.kind,
                    "v": version,
                    "h": digest,
                    "rol": actor.rol,
                    "actor": uid,
                    "estado": "VALIDA" if data.kind == "resolucion" else "NO_APLICA",
                },
            ).scalar_one()
            new_state = (
                "PENDIENTE_CONFIRMACION_DEMO"
                if data.kind == "resolucion"
                else row["estado"]
            )
            if data.kind == "resolucion":
                session.execute(
                    text(
                        "UPDATE expedientes.expedientes "
                        "SET estado = :s, actualizado_en = now(), version = version + 1 "
                        "WHERE id = CAST(:id AS uuid)"
                    ),
                    {"s": new_state, "id": cid},
                )
            append_event(
                session,
                tipo="deposito",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={"kind": data.kind, "document_id": str(doc)},
            )
            session.commit()
            return {
                "document": {"id": str(doc), "kind": data.kind, "sha256": digest},
                "state": new_state,
                "demo": True,
            }

    def confirm(self, actor: Actor, case_id: str) -> dict[str, Any]:
        self._authorize(actor, Accion.CONFIRMAR_DISPONIBILIDAD)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            if row["estado"] != "PENDIENTE_CONFIRMACION_DEMO":
                raise HTTPException(409, "Falta verificación de prueba")
            cid = str(row["id"])
            session.execute(
                text(
                    "UPDATE expedientes.expedientes "
                    "SET estado = 'LISTO_PARA_RETIRO', actualizado_en = now(), "
                    "    version = version + 1 WHERE id = CAST(:id AS uuid)"
                ),
                {"id": cid},
            )
            append_event(
                session,
                tipo="confirmacion_demo",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
            )
            append_event(
                session,
                tipo="aviso_simulado",
                actor_id="sistema",
                actor_rol="sistema",
                expediente_id=cid,
                datos={"canal": "simulado"},
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def add_slot(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        uid = self._actor_uuid(actor)
        if data.starts_at.tzinfo is None or data.starts_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Indique fecha futura con zona horaria")
        with self.Session() as session:
            sede_id = self._get_or_create_sede(session, data.site)
            try:
                crear_cupo(
                    session,
                    cupo_id=data.id,
                    sede_id=sede_id,
                    inicia_en=data.starts_at,
                    duracion_minutos=data.duration_minutes,
                    creado_por=uid,
                )
            except AgendaError as exc:
                session.rollback()
                raise HTTPException(422, str(exc)) from exc
            except IntegrityError as exc:
                session.rollback()
                msg = str(getattr(exc, "orig", exc)).lower()
                if "duplicate key" in msg or "cupos_pkey" in msg:
                    raise HTTPException(409, "Cupo existente") from exc
                raise HTTPException(422, "No se pudo crear el cupo") from exc
            append_event(
                session,
                tipo="cupo_creado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "cupo_id": data.id,
                    "site": data.site,
                    "starts_at": data.starts_at.isoformat(),
                },
            )
            session.commit()
            return {
                "id": data.id,
                "site": data.site,
                "starts_at": data.starts_at,
                "duration_minutes": data.duration_minutes,
            }

    def add_closure(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            sede_id = self._get_or_create_sede(session, data.site)
            session.execute(
                text(
                    "INSERT INTO agenda.cierres (dia, sede_id, motivo, creado_por) "
                    "VALUES (:d, CAST(:s AS uuid), :m, CAST(:a AS uuid)) "
                    "ON CONFLICT (dia, sede_id) DO UPDATE SET "
                    "motivo = EXCLUDED.motivo, creado_por = EXCLUDED.creado_por, "
                    "creado_en = now()"
                ),
                {"d": data.day, "s": sede_id, "m": data.reason, "a": uid},
            )
            append_event(
                session,
                tipo="cierre_calendario",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "day": data.day.isoformat(),
                    "site": data.site,
                    "reason": data.reason,
                },
            )
            session.commit()
            return {"day": data.day, "site": data.site, "reason": data.reason}

    def list_slots(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.LISTAR_CUPOS)
        with self.Session() as session:
            items = listar_cupos_disponibles(session)
            return [
                {
                    "id": item["id"],
                    "site": item.get("site", ""),
                    "starts_at": item["inicia_en"],
                    "duration_minutes": item["duracion_minutos"],
                }
                for item in items
            ]

    def book(self, actor: Actor, case_id: str, data: Any) -> dict[str, Any]:
        with self.Session() as session:
            row = self._load_case(session, case_id)
            self._authorize_case(actor, Accion.AGENDAR, row)
            cid = str(row["id"])
            uid = self._actor_uuid(actor)
            try:
                result = reservar_cupo(
                    session,
                    expediente_id=cid,
                    cupo_id=data.slot_id,
                    actor_id=uid,
                    motivo=data.reason,
                )
            except ExpedienteNoEncontrado as exc:
                raise HTTPException(404, "Expediente inexistente") from exc
            except MotivoRequerido as exc:
                session.rollback()
                raise HTTPException(422, str(exc)) from exc
            except (CupoNoDisponible, EstadoExpedienteInvalido) as exc:
                session.rollback()
                raise HTTPException(409, str(exc)) from exc
            except AgendaError as exc:
                session.rollback()
                raise HTTPException(409, "La fecha no admite citas") from exc
            append_event(
                session,
                tipo="cita",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={
                    "anterior": result["anterior_cupo_id"]
                    if result["reagendada"]
                    else None,
                    "nueva": result["cupo_id"],
                    "motivo": data.reason,
                },
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def deliver(self, actor: Actor, case_id: str, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.ENTREGAR)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            cid = str(row["id"])
            if row["estado"] != "TURNO_AGENDADO" or not data.identity_checked:
                raise HTTPException(409, "Se requiere turno e identidad verificada")
            cita_row = session.execute(
                text(
                    "SELECT id FROM agenda.citas "
                    "WHERE expediente_id = CAST(:e AS uuid) "
                    "  AND estado = 'ACTIVA' LIMIT 1"
                ),
                {"e": cid},
            ).first()
            if cita_row is None:
                raise HTTPException(409, "Se requiere turno e identidad verificada")
            cita_id = str(cita_row[0])
            new_state = (
                "PENDIENTE_CONSTANCIA_ENTREGA"
                if data.recipient == "familiar"
                else "ENTREGADO"
            )
            try:
                session.execute(
                    text(
                        "INSERT INTO expedientes.entregas "
                        "(expediente_id, cita_id, ureg_actor_id, receptor, identidad_verificada) "
                        "VALUES (CAST(:e AS uuid), CAST(:c AS uuid), CAST(:a AS uuid), "
                        "        :r, true)"
                    ),
                    {"e": cid, "c": cita_id, "a": uid, "r": data.recipient},
                )
            except IntegrityError as exc:
                session.rollback()
                raise HTTPException(409, "La entrega ya fue registrada") from exc
            session.execute(
                text(
                    "UPDATE expedientes.expedientes "
                    "SET estado = :s, actualizado_en = now(), version = version + 1 "
                    "WHERE id = CAST(:id AS uuid)"
                ),
                {"s": new_state, "id": cid},
            )
            append_event(
                session,
                tipo="entrega",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={"recipient": data.recipient},
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def upload_delivery_certificate(
        self, actor: Actor, case_id: str, data: Any
    ) -> dict[str, Any]:
        self._authorize(actor, Accion.SUBIR_CONSTANCIA_ENTREGA)
        uid = self._actor_uuid(actor)
        digest = sha256(data.content.encode("utf-8")).hexdigest()
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            cid = str(row["id"])
            if row["estado"] != "PENDIENTE_CONSTANCIA_ENTREGA":
                raise HTTPException(
                    409, "La constancia solo se carga tras un retiro por familiar"
                )
            entrega = session.execute(
                text(
                    "SELECT id, receptor FROM expedientes.entregas "
                    "WHERE expediente_id = CAST(:e AS uuid) FOR UPDATE"
                ),
                {"e": cid},
            ).mappings().first()
            if entrega is None or entrega["receptor"] != "familiar":
                raise HTTPException(
                    409, "La constancia solo se carga tras un retiro por familiar"
                )
            duplicate = session.execute(
                text(
                    "SELECT 1 FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) "
                    "  AND tipo = 'constancia_entrega' AND sha256 = :h LIMIT 1"
                ),
                {"e": cid, "h": digest},
            ).first()
            if duplicate is not None:
                raise HTTPException(409, "Documento duplicado")
            version = session.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) "
                    "  AND tipo = 'constancia_entrega'"
                ),
                {"e": cid},
            ).scalar_one()
            doc_id = session.execute(
                text(
                    "INSERT INTO expedientes.documentos "
                    "(expediente_id, tipo, version, sha256, nombre_archivo, "
                    " media_type, emisor_rol, emisor_id) "
                    "VALUES (CAST(:e AS uuid), 'constancia_entrega', :v, :h, "
                    "        :fn, :mt, 'uar', :actor) RETURNING id"
                ),
                {
                    "e": cid,
                    "v": version,
                    "h": digest,
                    "fn": data.file_name,
                    "mt": data.media_type,
                    "actor": uid,
                },
            ).scalar_one()
            session.execute(
                text(
                    "UPDATE expedientes.entregas "
                    "SET certificado_documento_id = CAST(:d AS uuid) "
                    "WHERE id = CAST(:e AS uuid)"
                ),
                {"d": str(doc_id), "e": str(entrega["id"])},
            )
            session.execute(
                text(
                    "UPDATE expedientes.expedientes "
                    "SET estado = 'ENTREGADO', actualizado_en = now(), "
                    "    version = version + 1 WHERE id = CAST(:id AS uuid)"
                ),
                {"id": cid},
            )
            append_event(
                session,
                tipo="constancia_entrega_cargada",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={"document_id": str(doc_id)},
            )
            session.commit()
            return {
                "document": {
                    "id": str(doc_id),
                    "kind": "constancia_entrega",
                    "sha256": digest,
                    "file_name": data.file_name,
                    "media_type": data.media_type,
                },
                "state": "ENTREGADO",
                "demo": True,
            }
