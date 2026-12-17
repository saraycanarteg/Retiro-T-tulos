"""Backend PostgreSQL de la API (C6): Store + auth/sesiones + RBAC + auditoría + agenda.

Se activa pasando `database_url` a `create_app`. Mantiene las mismas rutas,
estados y formas de respuesta que el backend en memoria; añade /auth/login,
/auth/logout y /auth/me, y registra cada operación en la bitácora encadenada
dentro de la misma transacción.
"""
from __future__ import annotations

import hmac
import json
import os
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .modules.criptografia.emision import verify_resolution

from .db.session import make_engine, make_session_factory
from .modules.agenda.calendario import (
    CalendarioError,
    TransicionCalendarioInvalida,
    VersionNoEncontrada,
    crear_version_calendario,
    listar_versiones_calendario,
    publicar_version_calendario,
)
from .modules.agenda.reservas import (
    AgendaError,
    CitaNoActiva,
    CupoNoDisponible,
    EstadoExpedienteInvalido,
    ExpedienteNoEncontrado,
    MomentoCancelacionInvalido,
    MotivoRequerido,
    cancelar_cita,
    cancelar_citas_por_cierre, contar_citas_en_cierre,
    crear_cupo,
    listar_cupos_disponibles,
    reservar_cupo,
)
from .modules.almacenamiento.storage import (
    DocumentStorage,
    StorageError,
    StorageNotFoundError,
    build_storage_from_env,
    build_storage_key,
)
from .modules.auditoria.service import append_event, verify_audit_chain
from .modules.catalogo import (
    MENSAJE_CARRERA_NO_HABILITADA,
    MENSAJE_CARRERA_NO_REGISTRADA,
    MENSAJE_SOLICITUD_DUPLICADA,
    es_elegible,
)
from .modules.cripto.profiles import CryptoProfile
from .modules.cripto.verifier import SignatureBundle, verify_document_signature
from .modules.demo_academics import demo_evidence, resolve_after_resubmission
from .modules.identidad.authz import (
    ROLES,
    Accion,
    Actor,
    PermisoDenegado,
    autorizar,
)
from .modules.identidad.passwords import hash_password, verify_password
from .modules.identidad.rate_limit import SlidingWindowRateLimiter
from .modules.revision import academic_status, validate_approval
from .modules.identidad.sessions import (
    DEFAULT_TTL,
    create_session,
    resolve_session,
    revoke_session,
)

COOKIE_NAME = "sesion"
CSRF_HEADER_NAME = "x-csrf-token"
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def derive_csrf_token(session_token: str) -> str:
    """Deriva un token CSRF ligado criptográficamente a la sesión (evita cookie no-HttpOnly)."""
    return hmac.new(session_token.encode("utf-8"), b"espe-csrf-v1", sha256).hexdigest()
_POST_LEGALIZATION_STATES = frozenset(
    {
        "PENDIENTE_CONFIRMACION_DEMO",
        "LISTO_PARA_RETIRO",
        "TURNO_AGENDADO",
        "PENDIENTE_CONSTANCIA_ENTREGA",
        "ENTREGADO",
    }
)
# Hash ficticio para que un usuario inexistente/inactivo cueste igual que uno real.
_DUMMY_PASSWORD_HASH = hash_password("dummy-password-para-timing-login")
_SQL_ROLE_FOR_USER = text(
    "SELECT rol FROM identidad.roles_asignados "
    "WHERE usuario_id = CAST(:uid AS uuid) "
    "ORDER BY CASE rol WHEN 'estudiante' THEN 1 WHEN 'director' THEN 2 "
    "WHEN 'uar' THEN 3 WHEN 'senescyt' THEN 4 ELSE 9 END LIMIT 1"
)
_SQL_LOAD_CASE = text(
    "SELECT e.id, e.estudiante_id, e.carrera_id, e.estado, e.motivo, "
    "       e.version, e.creado_en, e.actualizado_en, e.evidencia_revision, "
    "       c.nombre AS career, c.director_id AS career_director_id, "
    "       u.usuario AS student_username "
    "FROM expedientes.expedientes AS e "
    "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
    "JOIN identidad.usuarios AS u ON u.id = e.estudiante_id "
    "WHERE e.id = CAST(:id AS uuid)"
)
_SQL_LOAD_CASE_FOR_UPDATE = text(
    "SELECT e.id, e.estudiante_id, e.carrera_id, e.estado, e.motivo, "
    "       e.version, e.creado_en, e.actualizado_en, e.evidencia_revision, "
    "       c.nombre AS career, c.director_id AS career_director_id, "
    "       u.usuario AS student_username "
    "FROM expedientes.expedientes AS e "
    "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
    "JOIN identidad.usuarios AS u ON u.id = e.estudiante_id "
    "WHERE e.id = CAST(:id AS uuid) FOR UPDATE OF e"
)
_SQL_LIST_CASES_ALL = text(
    "SELECT e.id, e.estudiante_id, e.estado, e.motivo, "
    "       e.creado_en, e.actualizado_en, "
    "       c.nombre AS career, u.usuario AS student_username, "
    "       cu.id AS slot_id, s.nombre AS site, cu.inicia_en, "
    "       cu.duracion_minutos, en.receptor AS recipient, "
    "       en.entregado_en AS delivered_at, "
    "       (SELECT r.etapa FROM expedientes.revisiones AS r "
    "         WHERE r.expediente_id = e.id AND r.aprobado IS FALSE "
    "         ORDER BY r.creado_en DESC, r.id DESC LIMIT 1) AS last_detained_stage, "
    "       (SELECT d.creado_en FROM expedientes.documentos AS d "
    "         WHERE d.expediente_id = e.id AND d.tipo = 'resolucion' "
    "           AND d.estado_verificacion = 'VALIDA' "
    "         ORDER BY d.version DESC LIMIT 1) AS legalized_at "
    "FROM expedientes.expedientes AS e "
    "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
    "JOIN identidad.usuarios AS u ON u.id = e.estudiante_id "
    "LEFT JOIN agenda.citas AS ci "
    "       ON ci.expediente_id = e.id AND ci.estado = 'ACTIVA' "
    "LEFT JOIN agenda.cupos AS cu ON cu.id = ci.cupo_id "
    "LEFT JOIN agenda.sedes AS s ON s.id = cu.sede_id "
    "LEFT JOIN expedientes.entregas AS en "
    "       ON en.expediente_id = e.id "
    "ORDER BY e.creado_en DESC, e.id DESC "
    "LIMIT 200"
)
_SQL_LIST_CASES_STUDENT = text(
    "SELECT e.id, e.estudiante_id, e.estado, e.motivo, "
    "       e.creado_en, e.actualizado_en, "
    "       c.nombre AS career, u.usuario AS student_username, "
    "       cu.id AS slot_id, s.nombre AS site, cu.inicia_en, "
    "       cu.duracion_minutos, en.receptor AS recipient, "
    "       en.entregado_en AS delivered_at, "
    "       (SELECT r.etapa FROM expedientes.revisiones AS r "
    "         WHERE r.expediente_id = e.id AND r.aprobado IS FALSE "
    "         ORDER BY r.creado_en DESC, r.id DESC LIMIT 1) AS last_detained_stage, "
    "       (SELECT d.creado_en FROM expedientes.documentos AS d "
    "         WHERE d.expediente_id = e.id AND d.tipo = 'resolucion' "
    "           AND d.estado_verificacion = 'VALIDA' "
    "         ORDER BY d.version DESC LIMIT 1) AS legalized_at "
    "FROM expedientes.expedientes AS e "
    "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
    "JOIN identidad.usuarios AS u ON u.id = e.estudiante_id "
    "LEFT JOIN agenda.citas AS ci "
    "       ON ci.expediente_id = e.id AND ci.estado = 'ACTIVA' "
    "LEFT JOIN agenda.cupos AS cu ON cu.id = ci.cupo_id "
    "LEFT JOIN agenda.sedes AS s ON s.id = cu.sede_id "
    "LEFT JOIN expedientes.entregas AS en "
    "       ON en.expediente_id = e.id "
    "WHERE e.estudiante_id = CAST(:uid AS uuid) "
    "ORDER BY e.creado_en DESC, e.id DESC "
    "LIMIT 200"
)
_SQL_LIST_CASES_DIRECTOR = text(
    "SELECT e.id, e.estudiante_id, e.estado, e.motivo, "
    "       e.creado_en, e.actualizado_en, "
    "       c.nombre AS career, u.usuario AS student_username, "
    "       cu.id AS slot_id, s.nombre AS site, cu.inicia_en, "
    "       cu.duracion_minutos, en.receptor AS recipient, "
    "       en.entregado_en AS delivered_at, "
    "       (SELECT r.etapa FROM expedientes.revisiones AS r "
    "         WHERE r.expediente_id = e.id AND r.aprobado IS FALSE "
    "         ORDER BY r.creado_en DESC, r.id DESC LIMIT 1) AS last_detained_stage, "
    "       (SELECT d.creado_en FROM expedientes.documentos AS d "
    "         WHERE d.expediente_id = e.id AND d.tipo = 'resolucion' "
    "           AND d.estado_verificacion = 'VALIDA' "
    "         ORDER BY d.version DESC LIMIT 1) AS legalized_at "
    "FROM expedientes.expedientes AS e "
    "JOIN expedientes.carreras AS c ON c.id = e.carrera_id "
    "JOIN identidad.usuarios AS u ON u.id = e.estudiante_id "
    "LEFT JOIN agenda.citas AS ci "
    "       ON ci.expediente_id = e.id AND ci.estado = 'ACTIVA' "
    "LEFT JOIN agenda.cupos AS cu ON cu.id = ci.cupo_id "
    "LEFT JOIN agenda.sedes AS s ON s.id = cu.sede_id "
    "LEFT JOIN expedientes.entregas AS en "
    "       ON en.expediente_id = e.id "
    "WHERE c.director_id = CAST(:uid AS uuid) "
    "ORDER BY e.creado_en DESC, e.id DESC "
    "LIMIT 200"
)


_SQL_CASE_LIFECYCLE = text(
    "SELECT en.receptor AS recipient, en.entregado_en AS delivered_at, "
    "       (SELECT r.etapa FROM expedientes.revisiones AS r "
    "         WHERE r.expediente_id = e.id AND r.aprobado IS FALSE "
    "         ORDER BY r.creado_en DESC, r.id DESC LIMIT 1) AS last_detained_stage, "
    "       (SELECT d.creado_en FROM expedientes.documentos AS d "
    "         WHERE d.expediente_id = e.id AND d.tipo = 'resolucion' "
    "           AND d.estado_verificacion = 'VALIDA' "
    "         ORDER BY d.version DESC LIMIT 1) AS legalized_at "
    "FROM expedientes.expedientes AS e "
    "LEFT JOIN expedientes.entregas AS en ON en.expediente_id = e.id "
    "WHERE e.id = CAST(:e AS uuid)"
)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _lifecycle_view(estado: str, row: Any, actor_role: str) -> dict[str, Any]:
    """Etapa detenida, fecha de legalización y de entrega visibles en el expediente."""
    view: dict[str, Any] = {
        "detained_stage": row["last_detained_stage"] if estado == "DETENIDO" else None,
        "legalized_at": _iso(row["legalized_at"]),
        "delivered_at": _iso(row["delivered_at"]),
    }
    if actor_role == "estudiante":
        # El estudiante ve quién retiró su título (sin datos del familiar).
        view["recipient"] = row["recipient"]
    return view


class PostgresBackend:
    kind = "postgres"

    def __init__(
        self,
        database_url: str,
        *,
        allow_demo_auth: bool | None = None,
        storage: DocumentStorage | None = None,
        require_pki: bool | None = None,
        login_rate_limit: int | None = None,
        login_rate_window: int | None = None,
        trusted_proxy: bool | None = None,
    ):
        self.engine = make_engine(database_url)
        self.Session = make_session_factory(self.engine)
        # Seguro por defecto: solo se habilita con ESPE_ALLOW_DEMO_AUTH=1 (o flag).
        self.demo_auth_enabled = (
            os.getenv("ESPE_ALLOW_DEMO_AUTH", "0") == "1"
            if allow_demo_auth is None
            else bool(allow_demo_auth)
        )
        self.storage = storage or build_storage_from_env()
        self.demo_academic_data = os.getenv("ESPE_DEMO_ACADEMIC_DATA", "0") == "1"
        self.require_pki = (
            os.getenv("ESPE_REQUIRE_PKI_VERIFICATION", "0") == "1"
            if require_pki is None
            else bool(require_pki)
        )
        self.trusted_proxy = (
            os.getenv("ESPE_TRUSTED_PROXY", "0") == "1"
            if trusted_proxy is None
            else bool(trusted_proxy)
        )
        max_attempts = (
            int(os.getenv("ESPE_LOGIN_RATE_LIMIT", "10"))
            if login_rate_limit is None
            else int(login_rate_limit)
        )
        window_seconds = (
            int(os.getenv("ESPE_LOGIN_RATE_WINDOW", "60"))
            if login_rate_window is None
            else int(login_rate_window)
        )
        self._login_user_limiter = SlidingWindowRateLimiter(max_attempts, window_seconds)
        self._login_ip_limiter = SlidingWindowRateLimiter(
            max(max_attempts * 3, 30), window_seconds
        )

    def close(self) -> None:
        self.engine.dispose()

    # ------------------------------------------------------------------ auth
    @staticmethod
    def _token_with_source(request: Request) -> tuple[str | None, str | None]:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
            if token:
                return token, "bearer"
        cookie = request.cookies.get(COOKIE_NAME)
        if cookie:
            return cookie, "cookie"
        return None, None

    @classmethod
    def _token(cls, request: Request) -> str | None:
        token, _ = cls._token_with_source(request)
        return token

    @staticmethod
    def _check_csrf(request: Request, session_token: str) -> None:
        if request.method.upper() not in _MUTATING_METHODS:
            return
        header_token = request.headers.get(CSRF_HEADER_NAME, "")
        expected = derive_csrf_token(session_token)
        if not (header_token and hmac.compare_digest(expected, header_token)):
            raise HTTPException(403, "Token CSRF faltante o inválido")

    @staticmethod
    def _actor_uuid(actor: Actor) -> str:
        try:
            return str(UUID(str(actor.id)))
        except (ValueError, AttributeError) as exc:
            raise HTTPException(401, "Identidad de usuario inválida") from exc

    def _role_for_user(self, session: Session, user_id: str) -> str:
        role = session.execute(
            _SQL_ROLE_FOR_USER,
            {"uid": str(user_id)},
        ).scalar_one_or_none()
        if role is None:
            raise HTTPException(403, "Usuario sin rol asignado")
        return role

    def authenticate(self, request: Request) -> Actor:
        token, source = self._token_with_source(request)
        if token is not None:
            if source == "cookie":
                self._check_csrf(request, token)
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

    def login(self, usuario: str, password: str, *, client_ip: str = "unknown") -> dict[str, Any]:
        user_key = f"{client_ip}:{usuario.strip().lower()}"
        ip_ok, ip_retry = self._login_ip_limiter.check_and_record(client_ip)
        user_ok, user_retry = (
            self._login_user_limiter.check_and_record(user_key) if ip_ok else (False, ip_retry)
        )
        if not (ip_ok and user_ok):
            retry_after = max(ip_retry, user_retry, 1)
            with self.Session() as session:
                append_event(
                    session,
                    tipo="login_bloqueado_rate_limit",
                    actor_id=usuario.strip()[:80] or "desconocido",
                    actor_rol="sistema",
                    datos={"client_ip": client_ip, "retry_after": retry_after},
                )
                session.commit()
            raise HTTPException(
                429,
                "Demasiados intentos de inicio de sesión; intenta más tarde",
                headers={"Retry-After": str(retry_after)},
            )

        with self.Session() as session:
            # Preferencia determinista por nombre de usuario; luego por correo.
            row = session.execute(
                text(
                    "SELECT id, usuario, nombre_visible, password_hash, activo "
                    "FROM identidad.usuarios WHERE usuario = :u"
                ),
                {"u": usuario},
            ).mappings().first()
            if row is None:
                row = session.execute(
                    text(
                        "SELECT id, usuario, nombre_visible, password_hash, activo "
                        "FROM identidad.usuarios WHERE correo = :u"
                    ),
                    {"u": usuario},
                ).mappings().first()
            candidate_hash = (
                row["password_hash"]
                if row is not None and row["password_hash"]
                else _DUMMY_PASSWORD_HASH
            )
            verified = verify_password(candidate_hash, password)
            if not (
                row is not None
                and row["activo"]
                and row["password_hash"]
                and verified
            ):
                raise HTTPException(401, "Credenciales inválidas")
            uid = str(row["id"])
            role = self._role_for_user(session, uid)
            token, _ = create_session(session, uid)
            csrf_token = derive_csrf_token(token)
            append_event(
                session,
                tipo="inicio_sesion",
                actor_id=uid,
                actor_rol=role,
                datos={"usuario": row["usuario"]},
            )
            session.commit()
            return {
                # Contrato backend original
                "usuario": row["usuario"],
                "rol": role,
                "token": token,
                "expires_in": int(DEFAULT_TTL.total_seconds()),
                "csrf_token": csrf_token,
                # Compatibilidad con frontend/src/App.tsx (role, user_id, username, access_token)
                "role": role,
                "user_id": uid,
                "username": row["usuario"],
                "display_name": row["nombre_visible"] or row["usuario"],
                "access_token": token,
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
        if actor.rol == "director":
            assigned = case_row["career_director_id"]
            if assigned is None or str(assigned) != actor.id:
                # Anti-enumeración: un director solo accede a las carreras que dirige.
                raise HTTPException(404, "Expediente inexistente")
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
        stmt = _SQL_LOAD_CASE_FOR_UPDATE if for_update else _SQL_LOAD_CASE
        row = session.execute(stmt, {"id": cid}).mappings().first()
        if row is None:
            raise HTTPException(404, "Expediente inexistente")
        return row

    def _eligible_career_id(self, session: Session, student_id: str, nombre: str) -> str:
        """Carrera del catálogo habilitada por el CES y sin otra solicitud activa (RF-01)."""
        career = session.execute(
            text("SELECT id, ces_estado FROM expedientes.carreras WHERE nombre = :n"),
            {"n": nombre},
        ).mappings().first()
        if career is None:
            raise HTTPException(422, MENSAJE_CARRERA_NO_REGISTRADA)
        if not es_elegible(career["ces_estado"]):
            raise HTTPException(422, MENSAJE_CARRERA_NO_HABILITADA)
        career_id = str(career["id"])
        # Serializa solicitudes simultáneas del mismo estudiante y carrera.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"solicitud:{student_id}:{career_id}"},
        )
        active = session.execute(
            text(
                "SELECT 1 FROM expedientes.expedientes "
                "WHERE estudiante_id = CAST(:s AS uuid) AND carrera_id = CAST(:c AS uuid) "
                "  AND estado <> 'ENTREGADO' LIMIT 1"
            ),
            {"s": student_id, "c": career_id},
        ).first()
        if active is not None:
            raise HTTPException(409, MENSAJE_SOLICITUD_DUPLICADA)
        return career_id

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

    def _active_slot(self, session: Session, case_id: str) -> dict[str, Any] | None:
        row = session.execute(
            text(
                "SELECT cu.id AS slot_id, s.nombre AS site, cu.inicia_en, cu.duracion_minutos "
                "FROM agenda.citas AS ci "
                "JOIN agenda.cupos AS cu ON cu.id = ci.cupo_id "
                "JOIN agenda.sedes AS s ON s.id = cu.sede_id "
                "WHERE ci.expediente_id = CAST(:e AS uuid) AND ci.estado = 'ACTIVA' LIMIT 1"
            ),
            {"e": case_id},
        ).mappings().first()
        return self._slot_view(row) if row is not None else None

    @staticmethod
    def _slot_view(row: Any) -> dict[str, Any] | None:
        if row["slot_id"] is None:
            return None
        return {
            "id": str(row["slot_id"]),
            "site": row["site"],
            "starts_at": row["inicia_en"].isoformat(),
            "duration_minutes": row["duracion_minutos"],
        }

    def _documents(self, session: Session, case_id: str) -> list[dict[str, Any]]:
        rows = session.execute(
            text(
                "SELECT id, tipo, sha256, nombre_archivo, media_type, "
                "       storage_key, estado_verificacion, "
                "       COALESCE(jsonb_typeof(detalle_verificacion -> 'signature_bundle') = 'object', false) "
                "           AS has_cryptographic_signature "
                "FROM expedientes.documentos "
                "WHERE expediente_id = CAST(:e AS uuid) "
                "ORDER BY creado_en, version, id"
            ),
            {"e": case_id},
        ).mappings().all()
        return [
            {
                "id": str(r["id"]),
                "kind": r["tipo"],
                "sha256": r["sha256"],
                "file_name": r["nombre_archivo"],
                "media_type": r["media_type"],
                "storage_key": r["storage_key"],
                "verification_status": r["estado_verificacion"],
                "has_cryptographic_signature": r["has_cryptographic_signature"],
            }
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
        slot = self._active_slot(session, cid)
        result: dict[str, Any] = {
            "id": cid,
            "career": row["career"],
            "state": row["estado"],
            "reason": row["motivo"] or "",
            "appointment": slot["id"] if slot else None,
            "appointment_slot": slot,
            "created_at": row["creado_en"].isoformat() if row["creado_en"] else None,
            "updated_at": row["actualizado_en"].isoformat() if row["actualizado_en"] else None,
        }
        lifecycle = session.execute(_SQL_CASE_LIFECYCLE, {"e": cid}).mappings().one()
        result.update(_lifecycle_view(row["estado"], lifecycle, actor_role))
        result.update(_handoff_view(session, cid, row["estado"], actor_role))
        if actor_role == "uar":
            recipient, certificate = self._delivery_info(session, cid)
            result.update(
                student=str(row["estudiante_id"]),
                student_username=row["student_username"],
                documents=self._documents(session, cid),
                history=self._history(session, cid),
                recipient=recipient,
                delivery_certificate=certificate,
            )
        evidence = row["evidencia_revision"]
        if actor_role == "director":
            result["student_username"] = row["student_username"]
        if evidence is not None and actor_role in ("director", "uar"):
            curriculum = evidence.get("curriculum")
            result["review_evidence"] = {
                "source": evidence["source"],
                "academic_status": academic_status(curriculum),
            }
            if actor_role == "director":
                result["review_evidence"]["curriculum"] = curriculum
            else:
                result["review_evidence"]["documents"] = evidence["documents"]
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
        career = data.career.strip()
        with self.Session() as session:
            career_id = self._eligible_career_id(session, uid, career)
            evidence = None
            if self.demo_academic_data:
                username = session.execute(
                    text("SELECT usuario FROM identidad.usuarios WHERE id = CAST(:uid AS uuid)"),
                    {"uid": uid},
                ).scalar_one()
                evidence = demo_evidence(username, career)
            case_id = str(
                session.execute(
                    text(
                        "INSERT INTO expedientes.expedientes "
                        "(estudiante_id, carrera_id, evidencia_revision) "
                        "VALUES (CAST(:s AS uuid), CAST(:c AS uuid), CAST(:evidence AS jsonb)) "
                        "RETURNING id"
                    ),
                    {"s": uid, "c": career_id, "evidence": json.dumps(evidence) if evidence is not None else None},
                ).scalar_one()
            )
            append_event(
                session,
                tipo="solicitud",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=case_id,
                datos={"carrera": career, **({"evidencia_demo": True} if evidence is not None else {})},
            )
            session.commit()
            row = self._load_case(session, case_id)
            return self._case_view(session, row, actor.rol)

    def list_cases(self, actor: Actor) -> list[dict[str, Any]]:
        try:
            autorizar(
                actor,
                Accion.VER_EXPEDIENTE,
                es_propietario=(actor.rol == "estudiante"),
            )
        except PermisoDenegado as exc:
            raise HTTPException(403, "Rol no autorizado") from exc
        stmt = _SQL_LIST_CASES_ALL
        params: dict[str, Any] = {}
        if actor.rol == "estudiante":
            stmt = _SQL_LIST_CASES_STUDENT
            params["uid"] = self._actor_uuid(actor)
        elif actor.rol == "director":
            stmt = _SQL_LIST_CASES_DIRECTOR
            params["uid"] = self._actor_uuid(actor)
        with self.Session() as session:
            rows = session.execute(stmt, params).mappings().all()
            items: list[dict[str, Any]] = []
            for r in rows:
                slot = self._slot_view(r)
                item: dict[str, Any] = {
                    "id": str(r["id"]),
                    "career": r["career"],
                    "state": r["estado"],
                    "reason": r["motivo"] or "",
                    "appointment": slot["id"] if slot else None,
                    "appointment_slot": slot,
                    "created_at": r["creado_en"].isoformat() if r["creado_en"] else None,
                    "updated_at": r["actualizado_en"].isoformat() if r["actualizado_en"] else None,
                }
                if actor.rol == "director":
                    item["student_username"] = r["student_username"]
                if actor.rol == "uar":
                    item.update(
                        student=str(r["estudiante_id"]),
                        student_username=r["student_username"],
                        recipient=r["recipient"],
                    )
                item.update(_lifecycle_view(r["estado"], r, actor.rol))
                if actor.rol != "uar":
                    # La UAR lo consulta en el detalle: su listado llega a 200 expedientes.
                    item.update(_handoff_view(session, item["id"], r["estado"], actor.rol))
                items.append(item)
            return items

    def get_case(self, actor: Actor, case_id: str) -> dict[str, Any]:
        if actor.rol == "senescyt":
            raise HTTPException(403, "Rol no autorizado")
        with self.Session() as session:
            row = self._load_case(session, case_id)
            self._authorize_case(actor, Accion.VER_EXPEDIENTE, row)
            return self._case_view(session, row, actor.rol)

    def provisional_copy(self, actor: Actor, case_id: str) -> dict[str, Any]:
        if actor.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Rol no autorizado")
        with self.Session() as session:
            row = self._load_case(session, case_id)
            self._authorize_case(actor, Accion.VER_EXPEDIENTE, row)
            estado = row["estado"]
            if estado in _POST_LEGALIZATION_STATES:
                raise HTTPException(
                    410,
                    "La copia provisional dejó de estar disponible al recibirse la versión legalizada",
                )
            if estado == "DETENIDO":
                raise HTTPException(
                    409,
                    "La copia provisional no está disponible mientras el expediente esté detenido",
                )
            if estado != "EN_LEGALIZACION":
                raise HTTPException(
                    409,
                    "La copia provisional solo está disponible durante la legalización",
                )
            return {
                "case_id": str(row["id"]),
                "career": row["career"],
                "state": estado,
                "watermark": "COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACIÓN",
                "valid_for_official_use": False,
                "issued_at": datetime.now(timezone.utc).isoformat(),
            }

    def verify_audit(self, actor: Actor) -> dict[str, Any]:
        self._authorize(actor, Accion.VERIFICAR_AUDITORIA)
        with self.Session() as session:
            return verify_audit_chain(session).as_dict()

    def review(self, actor: Actor, case_id: str, stage: str, data: Any) -> dict[str, Any]:
        action = (
            Accion.REVISAR_CURRICULAR if stage == "curricular" else Accion.REVISAR_UAR
        )
        self._authorize(actor, action)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            self._authorize_case(actor, action, row)
            expected = (
                "SOLICITADO" if stage == "curricular" else "CURRICULO_APROBADO"
            )
            if row["estado"] != expected:
                raise HTTPException(409, "Transición inválida")
            if not data.approved and not data.reason.strip():
                raise HTTPException(422, "Indique el impedimento")
            evidence = row["evidencia_revision"]
            if data.approved and evidence is not None:
                validate_approval(evidence, stage, data.checked_documents)
            audit_data = {"approved": bool(data.approved), "reason": data.reason}
            if stage == "uar" and data.approved and evidence is not None:
                audit_data["checked_documents"] = sorted(data.checked_documents)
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
                datos=audit_data,
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def resubmit_case(self, actor: Actor, case_id: str, note: str = "") -> dict[str, Any]:
        if actor.rol != "estudiante":
            raise HTTPException(403, "Rol no autorizado")
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            self._authorize_case(actor, Accion.REINGRESAR, row)
            if row["estado"] != "DETENIDO":
                raise HTTPException(409, "El expediente no está detenido")
            cid = str(row["id"])
            revision = session.execute(
                text(
                    "SELECT etapa FROM expedientes.revisiones "
                    "WHERE expediente_id = CAST(:e AS uuid) AND aprobado IS FALSE "
                    "ORDER BY creado_en DESC, id DESC LIMIT 1"
                ),
                {"e": cid},
            ).first()
            if revision is None:
                raise HTTPException(409, "El expediente no tiene un impedimento registrado")
            etapa = str(revision[0])
            new_state = "SOLICITADO" if etapa == "curricular" else "CURRICULO_APROBADO"
            # Con datos demo, el reingreso simula que el estudiante completó lo observado.
            evidence = (
                resolve_after_resubmission(row["evidencia_revision"], etapa)
                if self.demo_academic_data else None
            )
            session.execute(
                text(
                    "UPDATE expedientes.expedientes "
                    "SET estado = :s, motivo = '', actualizado_en = now(), "
                    "    evidencia_revision = COALESCE(CAST(:evidence AS jsonb), evidencia_revision), "
                    "    version = version + 1 WHERE id = CAST(:id AS uuid)"
                ),
                {"s": new_state, "id": cid, "evidence": json.dumps(evidence) if evidence else None},
            )
            datos: dict[str, Any] = {"etapa": etapa}
            if note:
                datos["nota"] = note
            if evidence:
                datos["evidencia_demo_actualizada"] = True
            append_event(
                session,
                tipo="reingreso",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos=datos,
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def _load_crypto_profile(self, session: Session, profile_id: str) -> CryptoProfile | None:
        row = session.execute(
            text(
                "SELECT estado, definicion FROM expedientes.perfiles_criptograficos "
                "WHERE profile_id = :pid"
            ),
            {"pid": profile_id},
        ).mappings().first()
        if row is None:
            return None
        definition = dict(row["definicion"])
        definition["status"] = row["estado"]
        return CryptoProfile.model_validate(definition)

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
        content = data.raw_bytes()
        digest = sha256(content).hexdigest()
        expected_scope = "SENESCYT_MINEDEC" if data.kind == "resolucion" else "UREG"

        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            if row["estado"] != "EN_LEGALIZACION":
                raise HTTPException(409, "Estado no habilitado")
            cid = str(row["id"])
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

            verification_dict: dict[str, Any] | None = None
            detail_json: dict[str, Any] = {}
            verification_status = "NO_APLICA"
            is_demo = True

            if data.signature_bundle is not None:
                is_demo = False
                profile = self._load_crypto_profile(
                    session, data.signature_bundle.profile_id
                )
                if profile is None:
                    append_event(
                        session,
                        tipo="verificacion_fallida",
                        actor_id=uid,
                        actor_rol=actor.rol,
                        expediente_id=cid,
                        datos={
                            "kind": data.kind,
                            "profile_id": data.signature_bundle.profile_id,
                            "reason": "Perfil criptográfico inexistente",
                        },
                    )
                    session.commit()
                    raise HTTPException(422, "Perfil criptográfico inexistente")
                result = verify_document_signature(
                    case_id=cid,
                    kind=data.kind,
                    content_bytes=content,
                    bundle=data.signature_bundle,
                    profile=profile,
                    expected_role_scope=expected_scope,
                    is_historical=False,
                )
                verification_dict = result.to_dict()
                verification_status = result.status
                if result.status == "FALLIDA":
                    append_event(
                        session,
                        tipo="verificacion_fallida",
                        actor_id=uid,
                        actor_rol=actor.rol,
                        expediente_id=cid,
                        datos={
                            "kind": data.kind,
                            "profile_id": result.profile_id,
                            "reason": result.reason,
                        },
                    )
                    session.commit()
                    raise HTTPException(422, result.reason)
                detail_json = {
                    **verification_dict,
                    "signature_bundle": data.signature_bundle.model_dump(),
                }
            elif data.kind == "resolucion":
                if self.require_pki:
                    raise HTTPException(
                        422,
                        "La resolución requiere firma criptográfica verificable bajo el perfil activo",
                    )
                try:
                    stiven_ver = verify_resolution(
                        content,
                        data.expected_hash,
                        profile=data.profile,
                        signature_status=data.signature_status,
                        issuer=data.issuer,
                        certificate_status=data.certificate_status,
                    )
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                verification_dict = stiven_ver.to_dict()
                verification_status = stiven_ver.status
                detail_json = verification_dict
                if stiven_ver.status == "FALLIDA":
                    append_event(
                        session,
                        tipo="verificacion_fallida",
                        actor_id=uid,
                        actor_rol=actor.rol,
                        expediente_id=cid,
                        datos={
                            "kind": data.kind,
                            "profile": data.profile,
                            "reason": stiven_ver.reason,
                        },
                    )
                    session.commit()
                    raise HTTPException(422, stiven_ver.reason)

            version = session.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) AND tipo = :t"
                ),
                {"e": cid, "t": data.kind},
            ).scalar_one()
            storage_key = build_storage_key(
                cid, data.kind, version, digest, data.media_type
            )
            try:
                self.storage.put_bytes(storage_key, content, data.media_type)
            except StorageError as exc:
                raise HTTPException(502, f"Error de almacenamiento: {exc}") from exc

            file_name = data.file_name or f"{data.kind}-v{version}.pdf"
            doc = session.execute(
                text(
                    "INSERT INTO expedientes.documentos "
                    "(expediente_id, tipo, version, sha256, nombre_archivo, media_type, "
                    " storage_key, emisor_rol, emisor_id, estado_verificacion, "
                    " detalle_verificacion) "
                    "VALUES (CAST(:e AS uuid), :t, :v, :h, :fn, :mt, :sk, :rol, :actor, "
                    "        :estado, CAST(:det AS jsonb)) "
                    "RETURNING id"
                ),
                {
                    "e": cid,
                    "t": data.kind,
                    "v": version,
                    "h": digest,
                    "fn": file_name,
                    "mt": data.media_type,
                    "sk": storage_key,
                    "rol": actor.rol,
                    "actor": uid,
                    "estado": verification_status,
                    "det": json.dumps(detail_json, ensure_ascii=False),
                },
            ).scalar_one()
            new_state = (
                "PENDIENTE_CONFIRMACION_DEMO"
                if data.kind == "resolucion" and verification_status == "VALIDA"
                else row["estado"]
            )
            if new_state != row["estado"]:
                session.execute(
                    text(
                        "UPDATE expedientes.expedientes "
                        "SET estado = :s, actualizado_en = now(), version = version + 1 "
                        "WHERE id = CAST(:id AS uuid)"
                    ),
                    {"s": new_state, "id": cid},
                )
            event_type = (
                "verificacion_pendiente_revocacion"
                if verification_status == "PENDIENTE_REVOCACION"
                else "deposito"
            )
            append_event(
                session,
                tipo=event_type,
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={
                    "kind": data.kind,
                    "document_id": str(doc),
                    "storage_key": storage_key,
                    "verification_status": verification_status,
                    "has_cryptographic_signature": data.signature_bundle is not None,
                },
            )
            session.commit()
            response: dict[str, Any] = {
                "document": {
                    "id": str(doc),
                    "kind": data.kind,
                    "sha256": digest,
                    "file_name": file_name,
                    "media_type": data.media_type,
                    "storage_key": storage_key,
                    "verification_status": verification_status,
                    "has_cryptographic_signature": data.signature_bundle is not None,
                },
                "state": new_state,
                "demo": is_demo,
            }
            if verification_dict is not None:
                response["verification"] = verification_dict
            return response

    def verify_stored_document(
        self, actor: Actor, case_id: str, document_id: str, *, persist: bool = False
    ) -> dict[str, Any]:
        self._authorize(actor, Accion.VERIFICAR_DOCUMENTO)
        doc_uuid = self._parse_uuid(document_id, "Documento inexistente")
        with self.Session() as session:
            row = self._load_case(session, case_id)
            cid = str(row["id"])
            doc = session.execute(
                text(
                    "SELECT id, tipo, sha256, storage_key, estado_verificacion, detalle_verificacion "
                    "FROM expedientes.documentos "
                    "WHERE id = CAST(:d AS uuid) AND expediente_id = CAST(:e AS uuid)"
                ),
                {"d": doc_uuid, "e": cid},
            ).mappings().first()
            if doc is None:
                raise HTTPException(404, "Documento inexistente")
            detail = doc["detalle_verificacion"] or {}
            raw_bundle = detail.get("signature_bundle") if isinstance(detail, dict) else None
            if not raw_bundle:
                raise HTTPException(409, "El documento no posee firma criptográfica registrada")
            bundle = SignatureBundle.model_validate(raw_bundle)
            profile = self._load_crypto_profile(session, bundle.profile_id)
            if profile is None:
                raise HTTPException(404, "Perfil criptográfico histórico inexistente")
            if not doc["storage_key"]:
                raise HTTPException(404, "Documento sin objeto almacenado")
            try:
                content = self.storage.get_bytes(
                    doc["storage_key"], expected_sha256=doc["sha256"]
                )
            except StorageError as exc:
                raise HTTPException(500, str(exc)) from exc
            expected_scope = "SENESCYT_MINEDEC" if doc["tipo"] == "resolucion" else "UREG"
            result = verify_document_signature(
                case_id=cid,
                kind=doc["tipo"],
                content_bytes=content,
                bundle=bundle,
                profile=profile,
                expected_role_scope=expected_scope,
                is_historical=True,
                refresh_revocation=persist,
            )
            verification = result.to_dict()
            response = {
                "document_id": str(doc["id"]),
                "profile_status": profile.status,
                "historical_read": not persist,
                "verification": verification,
            }
            if persist:
                updated_detail = dict(detail)
                updated_detail.update(verification)
                session.execute(
                    text(
                        "UPDATE expedientes.documentos "
                        "SET estado_verificacion = :status, "
                        "    detalle_verificacion = CAST(:detail AS jsonb) "
                        "WHERE id = CAST(:d AS uuid) AND expediente_id = CAST(:e AS uuid)"
                    ),
                    {
                        "status": result.status,
                        "detail": json.dumps(updated_detail, ensure_ascii=False),
                        "d": doc_uuid,
                        "e": cid,
                    },
                )
                promoted = (
                    doc["tipo"] == "resolucion"
                    and result.status == "VALIDA"
                    and row["estado"] == "EN_LEGALIZACION"
                )
                state = "PENDIENTE_CONFIRMACION_DEMO" if promoted else row["estado"]
                if promoted:
                    session.execute(
                        text(
                            "UPDATE expedientes.expedientes "
                            "SET estado = :s, actualizado_en = now(), version = version + 1 "
                            "WHERE id = CAST(:id AS uuid)"
                        ),
                        {"s": state, "id": cid},
                    )
                append_event(
                    session,
                    tipo="reverificacion_documento",
                    actor_id=self._actor_uuid(actor),
                    actor_rol=actor.rol,
                    expediente_id=cid,
                    datos={
                        "document_id": str(doc["id"]),
                        "kind": doc["tipo"],
                        "previous_status": doc["estado_verificacion"],
                        "verification_status": result.status,
                        "promoted_case": promoted,
                    },
                )
                session.commit()
                response["state"] = state
                response["promoted_case"] = promoted
            return response

    def download_document(
        self, actor: Actor, case_id: str, document_id: str
    ) -> tuple[bytes, str, str, str]:
        self._authorize(actor, Accion.DESCARGAR_DOCUMENTO)
        doc_uuid = self._parse_uuid(document_id, "Documento inexistente")
        with self.Session() as session:
            row = self._load_case(session, case_id)
            cid = str(row["id"])
            doc = session.execute(
                text(
                    "SELECT sha256, nombre_archivo, media_type, storage_key "
                    "FROM expedientes.documentos "
                    "WHERE id = CAST(:d AS uuid) AND expediente_id = CAST(:e AS uuid)"
                ),
                {"d": doc_uuid, "e": cid},
            ).mappings().first()
            if doc is None or not doc["storage_key"]:
                raise HTTPException(404, "Documento inexistente")
            try:
                content = self.storage.get_bytes(
                    doc["storage_key"], expected_sha256=doc["sha256"]
                )
            except StorageNotFoundError as exc:
                raise HTTPException(404, "Archivo no encontrado en almacenamiento") from exc
            except StorageError as exc:
                raise HTTPException(500, str(exc)) from exc
            return (
                content,
                doc["media_type"] or "application/pdf",
                doc["nombre_archivo"] or f"{doc_uuid}.bin",
                doc["sha256"],
            )

    def list_crypto_profiles(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.GESTIONAR_PERFILES_CRIPTO)
        with self.Session() as session:
            rows = session.execute(
                text(
                    "SELECT profile_id, version, estado, definicion, "
                    "       creado_por, aprobado_por, creado_en, activado_en, revocado_en "
                    "FROM expedientes.perfiles_criptograficos "
                    "ORDER BY creado_en DESC, profile_id"
                )
            ).mappings().all()
            return [
                {
                    "profile_id": r["profile_id"],
                    "version": r["version"],
                    "status": r["estado"],
                    "created_by": str(r["creado_por"]) if r["creado_por"] else None,
                    "approved_by": str(r["aprobado_por"]) if r["aprobado_por"] else None,
                    "definition": {**dict(r["definicion"]), "status": r["estado"]},
                }
                for r in rows
            ]

    def create_crypto_profile(self, actor: Actor, data: CryptoProfile) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_PERFILES_CRIPTO)
        uid = self._actor_uuid(actor)
        definition = data.model_dump(mode="json")
        definition["status"] = "draft"
        with self.Session() as session:
            try:
                session.execute(
                    text(
                        "INSERT INTO expedientes.perfiles_criptograficos "
                        "(profile_id, version, estado, definicion, creado_por) "
                        "VALUES (:pid, :ver, 'draft', CAST(:def AS jsonb), CAST(:uid AS uuid))"
                    ),
                    {
                        "pid": data.profile_id,
                        "ver": data.version,
                        "def": json.dumps(definition, ensure_ascii=False),
                        "uid": uid,
                    },
                )
            except IntegrityError as exc:
                session.rollback()
                raise HTTPException(409, "El perfil criptográfico ya existe") from exc
            append_event(
                session,
                tipo="perfil_cripto_creado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={"profile_id": data.profile_id, "version": data.version},
            )
            session.commit()
            return {
                "profile_id": data.profile_id,
                "version": data.version,
                "status": "draft",
                "created_by": uid,
                "approved_by": None,
                "definition": definition,
            }

    def activate_crypto_profile(self, actor: Actor, profile_id: str) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_PERFILES_CRIPTO)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = session.execute(
                text(
                    "SELECT profile_id, version, estado, definicion, creado_por "
                    "FROM expedientes.perfiles_criptograficos "
                    "WHERE profile_id = :pid FOR UPDATE"
                ),
                {"pid": profile_id},
            ).mappings().first()
            if row is None:
                raise HTTPException(404, "Perfil criptográfico inexistente")
            if row["estado"] == "revoked":
                raise HTTPException(409, "No se puede activar un perfil revocado")
            if row["creado_por"] is not None and str(row["creado_por"]) == uid:
                raise HTTPException(
                    409, "La activación requiere aprobación dual (un segundo actor UAR)"
                )
            session.execute(
                text(
                    "UPDATE expedientes.perfiles_criptograficos "
                    "SET estado = 'deprecated', "
                    "    definicion = jsonb_set(definicion, '{status}', '\"deprecated\"') "
                    "WHERE estado = 'active' AND profile_id <> :pid"
                ),
                {"pid": profile_id},
            )
            new_def = {**dict(row["definicion"]), "status": "active"}
            session.execute(
                text(
                    "UPDATE expedientes.perfiles_criptograficos "
                    "SET estado = 'active', aprobado_por = CAST(:uid AS uuid), "
                    "    activado_en = now(), definicion = CAST(:def AS jsonb) "
                    "WHERE profile_id = :pid"
                ),
                {
                    "uid": uid,
                    "def": json.dumps(new_def, ensure_ascii=False),
                    "pid": profile_id,
                },
            )
            append_event(
                session,
                tipo="perfil_cripto_activado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={"profile_id": profile_id, "version": row["version"]},
            )
            session.commit()
            return {
                "profile_id": profile_id,
                "version": row["version"],
                "status": "active",
                "created_by": str(row["creado_por"]) if row["creado_por"] else None,
                "approved_by": uid,
                "definition": new_def,
            }

    def revoke_crypto_profile(self, actor: Actor, profile_id: str) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_PERFILES_CRIPTO)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = session.execute(
                text(
                    "SELECT profile_id, version, estado, definicion, creado_por, aprobado_por "
                    "FROM expedientes.perfiles_criptograficos "
                    "WHERE profile_id = :pid FOR UPDATE"
                ),
                {"pid": profile_id},
            ).mappings().first()
            if row is None:
                raise HTTPException(404, "Perfil criptográfico inexistente")
            new_def = {**dict(row["definicion"]), "status": "revoked"}
            session.execute(
                text(
                    "UPDATE expedientes.perfiles_criptograficos "
                    "SET estado = 'revoked', revocado_en = now(), "
                    "    definicion = CAST(:def AS jsonb) "
                    "WHERE profile_id = :pid"
                ),
                {"def": json.dumps(new_def, ensure_ascii=False), "pid": profile_id},
            )
            append_event(
                session,
                tipo="perfil_cripto_revocado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={"profile_id": profile_id, "version": row["version"]},
            )
            session.commit()
            return {
                "profile_id": profile_id,
                "version": row["version"],
                "status": "revoked",
                "created_by": str(row["creado_por"]) if row["creado_por"] else None,
                "approved_by": str(row["aprobado_por"]) if row["aprobado_por"] else None,
                "definition": new_def,
            }

    def confirm(self, actor: Actor, case_id: str) -> dict[str, Any]:
        self._authorize(actor, Accion.CONFIRMAR_DISPONIBILIDAD)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id, for_update=True)
            if row["estado"] != "PENDIENTE_CONFIRMACION_DEMO":
                raise HTTPException(409, "Falta verificación de prueba")
            cid = str(row["id"])
            resolution = session.execute(
                text(
                    "SELECT estado_verificacion FROM expedientes.documentos "
                    "WHERE expediente_id = CAST(:e AS uuid) AND tipo = 'resolucion' "
                    "ORDER BY version DESC LIMIT 1"
                ),
                {"e": cid},
            ).first()
            if resolution is None or resolution[0] != "VALIDA":
                raise HTTPException(
                    409,
                    "La verificación no es válida; se bloquea el aviso",
                )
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

    def upsert_site(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_SEDES)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            try:
                row = session.execute(
                    text(
                        "INSERT INTO agenda.sedes "
                        "(nombre, provincia, canton, zona_horaria, hora_apertura, hora_cierre) "
                        "VALUES (:n, :p, :c, :z, CAST(:ha AS time), CAST(:hc AS time)) "
                        "ON CONFLICT (nombre) DO UPDATE SET "
                        "provincia = EXCLUDED.provincia, canton = EXCLUDED.canton, "
                        "zona_horaria = EXCLUDED.zona_horaria, "
                        "hora_apertura = EXCLUDED.hora_apertura, "
                        "hora_cierre = EXCLUDED.hora_cierre "
                        "RETURNING id, nombre, provincia, canton, zona_horaria, "
                        "hora_apertura, hora_cierre"
                    ),
                    {
                        "n": data.nombre,
                        "p": data.provincia,
                        "c": data.canton,
                        "z": data.zona_horaria,
                        "ha": data.hora_apertura,
                        "hc": data.hora_cierre,
                    },
                ).mappings().one()
            except IntegrityError as exc:
                session.rollback()
                raise HTTPException(
                    409,
                    "El nuevo horario o zona horaria deja cupos existentes fuera de la jornada",
                ) from exc
            append_event(
                session,
                tipo="sede_configurada",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "site": data.nombre,
                    "provincia": data.provincia,
                    "canton": data.canton,
                    "zona_horaria": data.zona_horaria,
                },
            )
            session.commit()
            return {
                "id": str(row["id"]),
                "nombre": row["nombre"],
                "provincia": row["provincia"],
                "canton": row["canton"],
                "zona_horaria": row["zona_horaria"],
                "hora_apertura": row["hora_apertura"],
                "hora_cierre": row["hora_cierre"],
            }

    def assign_director(self, actor: Actor, career_name: str, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.ASIGNAR_DIRECTOR)
        uid = self._actor_uuid(actor)
        career_name = (career_name or "").strip()
        if not career_name:
            raise HTTPException(422, "Nombre de carrera vacío")
        director_id = str(data.director_id)
        with self.Session() as session:
            valid = session.execute(
                text(
                    "SELECT 1 FROM identidad.usuarios AS u "
                    "JOIN identidad.roles_asignados AS r ON r.usuario_id = u.id "
                    "WHERE u.id = CAST(:d AS uuid) AND u.activo IS TRUE "
                    "  AND r.rol = 'director' LIMIT 1"
                ),
                {"d": director_id},
            ).first()
            if valid is None:
                raise HTTPException(422, "El usuario no es un director activo")
            career_id = session.execute(
                text(
                    "INSERT INTO expedientes.carreras (nombre, director_id) "
                    "VALUES (:n, CAST(:d AS uuid)) "
                    "ON CONFLICT (nombre) DO UPDATE SET director_id = EXCLUDED.director_id "
                    "RETURNING id"
                ),
                {"n": career_name, "d": director_id},
            ).scalar_one()
            append_event(
                session,
                tipo="director_asignado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={"carrera": career_name, "director_id": director_id},
            )
            session.commit()
            return {
                "career_id": str(career_id),
                "career": career_name,
                "director_id": director_id,
            }

    def list_careers(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.VER_CATALOGO)
        with self.Session() as session:
            rows = session.execute(
                text(
                    "SELECT c.id, c.nombre, c.ces_estado, c.director_id, "
                    "       u.usuario AS director_username "
                    "FROM expedientes.carreras AS c "
                    "LEFT JOIN identidad.usuarios AS u ON u.id = c.director_id "
                    "ORDER BY c.nombre"
                )
            ).mappings().all()
        if actor.rol != "uar":
            # Estudiante y director solo ven las carreras que admiten solicitudes.
            return [
                {"name": r["nombre"], "ces_estado": r["ces_estado"]}
                for r in rows
                if es_elegible(r["ces_estado"])
            ]
        return [
            {
                "id": str(r["id"]),
                "name": r["nombre"],
                "ces_estado": r["ces_estado"],
                "eligible": es_elegible(r["ces_estado"]),
                "director_id": str(r["director_id"]) if r["director_id"] else None,
                "director_username": r["director_username"],
            }
            for r in rows
        ]

    def upsert_career(self, actor: Actor, career_name: str, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CARRERAS)
        uid = self._actor_uuid(actor)
        career_name = (career_name or "").strip()
        if not career_name or len(career_name) > 120:
            raise HTTPException(422, "Nombre de carrera inválido")
        with self.Session() as session:
            row = session.execute(
                text(
                    "INSERT INTO expedientes.carreras (nombre, ces_estado) VALUES (:n, :c) "
                    "ON CONFLICT (nombre) DO UPDATE SET ces_estado = EXCLUDED.ces_estado "
                    "RETURNING id, nombre, ces_estado, director_id"
                ),
                {"n": career_name, "c": data.ces_estado},
            ).mappings().one()
            append_event(
                session,
                tipo="carrera_registrada",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={"carrera": career_name, "ces_estado": data.ces_estado},
            )
            session.commit()
            return {
                "id": str(row["id"]),
                "name": row["nombre"],
                "ces_estado": row["ces_estado"],
                "eligible": es_elegible(row["ces_estado"]),
                "director_id": str(row["director_id"]) if row["director_id"] else None,
            }

    def list_directors(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.ASIGNAR_DIRECTOR)
        with self.Session() as session:
            rows = session.execute(
                text(
                    "SELECT u.id, u.usuario, u.nombre_visible "
                    "FROM identidad.usuarios AS u "
                    "JOIN identidad.roles_asignados AS r ON r.usuario_id = u.id "
                    "WHERE r.rol = 'director' AND u.activo IS TRUE "
                    "ORDER BY u.usuario"
                )
            ).mappings().all()
            return [
                {
                    "id": str(r["id"]),
                    "username": r["usuario"],
                    "display_name": r["nombre_visible"] or r["usuario"],
                }
                for r in rows
            ]

    def list_sites(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.GESTIONAR_SEDES)
        with self.Session() as session:
            rows = session.execute(
                text(
                    "SELECT id, nombre, provincia, canton, zona_horaria, "
                    "       hora_apertura, hora_cierre "
                    "FROM agenda.sedes ORDER BY nombre"
                )
            ).mappings().all()
            return [
                {
                    "id": str(r["id"]),
                    "nombre": r["nombre"],
                    "provincia": r["provincia"],
                    "canton": r["canton"],
                    "zona_horaria": r["zona_horaria"],
                    "hora_apertura": r["hora_apertura"],
                    "hora_cierre": r["hora_cierre"],
                }
                for r in rows
            ]

    def list_calendar_versions(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.GESTIONAR_CALENDARIO)
        with self.Session() as session:
            return listar_versiones_calendario(session)

    def create_calendar_version(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CALENDARIO)
        uid = self._actor_uuid(actor)
        feriados = [
            {
                "fecha": f.fecha,
                "tipo": f.tipo,
                "ambito": f.ambito,
                "provincia": f.provincia,
                "canton": f.canton,
                "sede_id": str(f.sede_id) if f.sede_id is not None else None,
                "motivo": f.motivo,
                "fuente": f.fuente or data.fuente,
            }
            for f in data.feriados
        ]
        with self.Session() as session:
            try:
                version_id = crear_version_calendario(
                    session,
                    anio=data.anio,
                    fuente=data.fuente,
                    feriados=feriados,
                    creado_por=uid,
                )
            except (CalendarioError, ValueError) as exc:
                session.rollback()
                raise HTTPException(422, str(exc)) from exc
            except IntegrityError as exc:
                session.rollback()
                raise HTTPException(422, "Feriado con ámbito o referencia inválidos") from exc
            version = session.execute(
                text(
                    "SELECT version FROM agenda.calendario_versiones "
                    "WHERE id = CAST(:id AS uuid)"
                ),
                {"id": version_id},
            ).scalar_one()
            append_event(
                session,
                tipo="calendario_version_creada",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "version_id": version_id,
                    "anio": data.anio,
                    "version": version,
                    "fuente": data.fuente,
                },
            )
            session.commit()
            return {
                "id": version_id,
                "anio": data.anio,
                "version": version,
                "estado": "borrador",
            }

    def publish_calendar_version(self, actor: Actor, version_id: str) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CALENDARIO)
        uid = self._actor_uuid(actor)
        vid = self._parse_uuid(version_id, "Versión de calendario inexistente")
        with self.Session() as session:
            try:
                result = publicar_version_calendario(
                    session, version_id=vid, publicado_por=uid
                )
            except VersionNoEncontrada as exc:
                raise HTTPException(404, str(exc)) from exc
            except TransicionCalendarioInvalida as exc:
                session.rollback()
                raise HTTPException(409, str(exc)) from exc
            except CalendarioError as exc:
                session.rollback()
                raise HTTPException(422, str(exc)) from exc
            except IntegrityError as exc:
                session.rollback()
                raise HTTPException(409, "Otro calendario fue publicado simultáneamente") from exc
            append_event(
                session,
                tipo="calendario_version_publicada",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "version_id": result["id"],
                    "anio": result["anio"],
                    "version": result["version"],
                },
            )
            session.commit()
            return result

    def add_slot(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        uid = self._actor_uuid(actor)
        if data.starts_at.tzinfo is None or data.starts_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Indique fecha futura con zona horaria")
        with self.Session() as session:
            sede_id = self._get_or_create_sede(session, data.site)
            try:
                row = crear_cupo(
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
            cupo_id = str(row["id"])
            append_event(
                session,
                tipo="cupo_creado",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "cupo_id": cupo_id,
                    "site": data.site,
                    "starts_at": data.starts_at.isoformat(),
                },
            )
            session.commit()
            return {
                "id": cupo_id,
                "site": data.site,
                "starts_at": row["inicia_en"],
                "duration_minutes": row["duracion_minutos"],
            }

    def add_closure(self, actor: Actor, data: Any) -> dict[str, Any]:
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            sede_id = self._get_or_create_sede(session, data.site)
            session.execute(
                text(
                    "INSERT INTO agenda.cierres "
                    "(dia, sede_id, motivo, fuente, creado_por) "
                    "VALUES (:d, CAST(:s AS uuid), :m, :f, CAST(:a AS uuid)) "
                    "ON CONFLICT (dia, sede_id) DO UPDATE SET "
                    "motivo = EXCLUDED.motivo, fuente = EXCLUDED.fuente, "
                    "creado_por = EXCLUDED.creado_por, creado_en = now()"
                ),
                {
                    "d": data.day,
                    "s": sede_id,
                    "m": data.reason,
                    "f": data.fuente,
                    "a": uid,
                },
            )
            cancelled = cancelar_citas_por_cierre(session, sede_id=sede_id, dia=data.day)
            append_event(
                session,
                tipo="cierre_calendario",
                actor_id=uid,
                actor_rol=actor.rol,
                datos={
                    "day": data.day.isoformat(),
                    "site": data.site,
                    "reason": data.reason,
                    "fuente": data.fuente,
                    "citas_canceladas": len(cancelled),
                },
            )
            for item in cancelled:
                # El estudiante vuelve a LISTO_PARA_RETIRO y debe elegir otro turno.
                append_event(
                    session,
                    tipo="cita_cancelada",
                    actor_id=uid,
                    actor_rol=actor.rol,
                    expediente_id=item["case_id"],
                    datos={
                        "slot_id": item["slot_id"],
                        "motivo": f"Cierre de sede: {data.reason}",
                        "origen": "cierre",
                    },
                )
                append_event(
                    session,
                    tipo="aviso_simulado",
                    actor_id="sistema",
                    actor_rol="sistema",
                    expediente_id=item["case_id"],
                    datos={"canal": "simulado", "motivo": "cita_cancelada_por_cierre"},
                )
            session.commit()
            return {
                "day": data.day,
                "site": data.site,
                "reason": data.reason,
                "fuente": data.fuente,
                "cancelled_appointments": cancelled,
            }

    def preview_closure(self, actor: Actor, data: Any) -> dict[str, Any]:
        """Cuántos turnos cancelaría el cierre; no registra nada."""
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        with self.Session() as session:
            preview = contar_citas_en_cierre(session, sede_nombre=data.site, dia=data.day)
        return {"day": data.day, "site": data.site, **preview}

    def list_closures(self, actor: Actor) -> list[dict[str, Any]]:
        self._authorize(actor, Accion.GESTIONAR_CUPOS)
        with self.Session() as session:
            rows = session.execute(
                text(
                    "SELECT ci.dia, s.nombre AS site, ci.motivo, ci.fuente "
                    "FROM agenda.cierres AS ci "
                    "JOIN agenda.sedes AS s ON s.id = ci.sede_id "
                    "WHERE ci.dia >= CAST(now() AT TIME ZONE 'America/Guayaquil' AS date) "
                    "ORDER BY ci.dia, s.nombre LIMIT 200"
                )
            ).mappings().all()
            return [
                {
                    "day": r["dia"].isoformat(),
                    "site": r["site"],
                    "reason": r["motivo"],
                    "fuente": r["fuente"],
                }
                for r in rows
            ]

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
        if actor.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Rol no autorizado")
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
            if result.get("idempotente"):
                # Mismo cupo activo: no-op sin evento ni escritura nueva.
                return self._case_view(session, row, actor.rol)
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

    def cancel_appointment(self, actor: Actor, case_id: str, data: Any) -> dict[str, Any]:
        if data.no_show:
            # La inasistencia la registra UAR en ventanilla, tras la hora del turno.
            self._authorize(actor, Accion.ENTREGAR)
        elif actor.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Rol no autorizado")
        uid = self._actor_uuid(actor)
        with self.Session() as session:
            row = self._load_case(session, case_id)
            self._authorize_case(actor, Accion.CANCELAR_CITA, row)
            cid = str(row["id"])
            try:
                result = cancelar_cita(session, expediente_id=cid, inasistencia=data.no_show)
            except ExpedienteNoEncontrado as exc:
                raise HTTPException(404, "Expediente inexistente") from exc
            except (EstadoExpedienteInvalido, CitaNoActiva, MomentoCancelacionInvalido) as exc:
                session.rollback()
                detail = str(exc)
                if actor.rol == "estudiante" and isinstance(exc, MomentoCancelacionInvalido):
                    detail = exc.para_estudiante
                raise HTTPException(409, detail) from exc
            append_event(
                session,
                tipo="inasistencia" if data.no_show else "cita_cancelada",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos={"slot_id": result["cupo_id"], "motivo": data.reason},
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
            motivo_rechazo = (data.reason or "").strip()
            if row["estado"] != "TURNO_AGENDADO" or not data.identity_checked:
                if not motivo_rechazo:
                    motivo_rechazo = (
                        "Cotejo de identidad no confirmado"
                        if not data.identity_checked
                        else "Expediente no está en TURNO_AGENDADO"
                    )
                append_event(
                    session,
                    tipo="entrega_rechazada",
                    actor_id=uid,
                    actor_rol=actor.rol,
                    expediente_id=cid,
                    datos={"recipient": data.recipient, "reason": motivo_rechazo},
                )
                session.commit()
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
                append_event(
                    session,
                    tipo="entrega_rechazada",
                    actor_id=uid,
                    actor_rol=actor.rol,
                    expediente_id=cid,
                    datos={
                        "recipient": data.recipient,
                        "reason": motivo_rechazo
                        or "Expediente sin cita activa para entrega",
                    },
                )
                session.commit()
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
            session.execute(
                text(
                    "UPDATE agenda.citas SET estado = 'COMPLETADA' "
                    "WHERE id = CAST(:c AS uuid)"
                ),
                {"c": cita_id},
            )
            datos_entrega: dict[str, Any] = {"recipient": data.recipient}
            if motivo_rechazo:
                datos_entrega["reason"] = motivo_rechazo
            append_event(
                session,
                tipo="entrega",
                actor_id=uid,
                actor_rol=actor.rol,
                expediente_id=cid,
                datos=datos_entrega,
            )
            session.commit()
            row = self._load_case(session, cid)
            return self._case_view(session, row, actor.rol)

    def upload_delivery_certificate(
        self, actor: Actor, case_id: str, data: Any
    ) -> dict[str, Any]:
        self._authorize(actor, Accion.SUBIR_CONSTANCIA_ENTREGA)
        uid = self._actor_uuid(actor)
        content = data.raw_bytes()
        digest = sha256(content).hexdigest()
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
            storage_key = build_storage_key(
                cid, "constancia_entrega", version, digest, data.media_type
            )
            try:
                self.storage.put_bytes(storage_key, content, data.media_type)
            except StorageError as exc:
                raise HTTPException(502, f"Error de almacenamiento: {exc}") from exc
            doc_id = session.execute(
                text(
                    "INSERT INTO expedientes.documentos "
                    "(expediente_id, tipo, version, sha256, nombre_archivo, "
                    " media_type, storage_key, emisor_rol, emisor_id) "
                    "VALUES (CAST(:e AS uuid), 'constancia_entrega', :v, :h, "
                    "        :fn, :mt, :sk, 'uar', :actor) RETURNING id"
                ),
                {
                    "e": cid,
                    "v": version,
                    "h": digest,
                    "fn": data.file_name,
                    "mt": data.media_type,
                    "sk": storage_key,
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
                datos={"document_id": str(doc_id), "storage_key": storage_key},
            )
            session.commit()
            return {
                "document": {
                    "id": str(doc_id),
                    "kind": "constancia_entrega",
                    "sha256": digest,
                    "file_name": data.file_name,
                    "media_type": data.media_type,
                    "storage_key": storage_key,
                },
                "state": "ENTREGADO",
                "demo": False,
            }


# --- Traspasos entre roles -------------------------------------------------
# Se definen al final del módulo para no desplazar los hallazgos revisados de Semgrep.
_SQL_LAST_RESUBMISSION = text(
    "SELECT ev.ocurrido_en AS at, ev.datos->>'etapa' AS stage, ev.datos->>'nota' AS note, "
    "       (SELECT r.motivo FROM expedientes.revisiones AS r "
    "         WHERE r.expediente_id = ev.expediente_id AND r.aprobado IS FALSE "
    "           AND r.etapa = ev.datos->>'etapa' "
    "         ORDER BY r.creado_en DESC, r.id DESC LIMIT 1) AS previous_reason "
    "FROM auditoria.eventos AS ev "
    "WHERE ev.expediente_id = CAST(:e AS uuid) AND ev.tipo = 'reingreso' "
    "ORDER BY ev.seq DESC LIMIT 1"
)
_SQL_LAST_CANCELLATION = text(
    "SELECT ev.ocurrido_en AS at, ev.tipo, ev.actor_rol, "
    "       ev.datos->>'motivo' AS reason, ev.datos->>'origen' AS origin "
    "FROM auditoria.eventos AS ev "
    "WHERE ev.expediente_id = CAST(:e AS uuid) "
    "  AND ev.tipo IN ('cita_cancelada', 'inasistencia') "
    "ORDER BY ev.seq DESC LIMIT 1"
)
# Etapa de revisión que espera cada estado tras un reingreso.
_PENDING_REVIEW_STAGE = {"SOLICITADO": "curricular", "CURRICULO_APROBADO": "uar"}


def _cancellation_kind(tipo: str, origin: str | None, actor_rol: str) -> str:
    """cierre, inasistencia, estudiante o uar: quién o qué canceló el turno."""
    if origin == "cierre":
        return "cierre"
    if tipo == "inasistencia":
        return "inasistencia"
    return "estudiante" if actor_rol == "estudiante" else "uar"


def _handoff_view(session: Session, cid: str, estado: str, actor_role: str) -> dict[str, Any]:
    """Contexto que deja un rol al siguiente: nota de reingreso y último turno cancelado."""
    view: dict[str, Any] = {}
    stage = _PENDING_REVIEW_STAGE.get(estado)
    # El director solo ve los reingresos que vuelven a su revisión curricular.
    if stage and (actor_role == "uar" or (actor_role == "director" and stage == "curricular")):
        row = session.execute(_SQL_LAST_RESUBMISSION, {"e": cid}).mappings().first()
        if row is not None and row["stage"] == stage:
            view["resubmission"] = {
                "at": _iso(row["at"]),
                "stage": stage,
                "note": row["note"] or "",
                "previous_reason": row["previous_reason"] or "",
            }
    if estado == "LISTO_PARA_RETIRO" and actor_role in ("estudiante", "uar"):
        row = session.execute(_SQL_LAST_CANCELLATION, {"e": cid}).mappings().first()
        if row is not None:
            view["last_cancellation"] = {
                "at": _iso(row["at"]),
                "kind": _cancellation_kind(row["tipo"], row["origin"], row["actor_rol"]),
                "reason": row["reason"] or "",
            }
    return view
