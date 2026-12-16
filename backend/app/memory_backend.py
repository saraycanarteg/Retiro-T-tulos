"""Backend en memoria del prototipo (modo por defecto / pruebas sin PostgreSQL).

Replica la lógica original de main.py y conserva la API de `Store` para que los
tests existentes sigan funcionando sin base de datos.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request

from .domain import Case, Store, demo_verify, uid
from .modules.identidad.authz import ROLES, Actor

ECUADOR = ZoneInfo("America/Guayaquil")
NATIONAL_HOLIDAYS_2027 = {
    date(2027, 1, 1),
    date(2027, 2, 8),
    date(2027, 2, 9),
    date(2027, 3, 26),
    date(2027, 4, 30),
    date(2027, 5, 24),
    date(2027, 8, 9),
    date(2027, 10, 8),
    date(2027, 11, 1),
    date(2027, 11, 2),
    date(2027, 12, 25),
}
ROLE_HEADER = "x-demo-role"
USER_HEADER = "x-demo-user"


class MemoryBackend:
    kind = "memory"

    def __init__(self, store: Store):
        self.store = store
        self.career_directors: dict[str, str] = {}

    # --- autenticación ---
    def authenticate(self, request: Request) -> Actor:
        user = request.headers.get(USER_HEADER)
        role = request.headers.get(ROLE_HEADER)
        if not user or role not in ROLES:
            raise HTTPException(422, "Cabeceras de demostración inválidas")
        return Actor(id=user, rol=role)

    def login(self, usuario: str, password: str) -> dict[str, Any]:
        raise HTTPException(
            501, "El inicio de sesión solo está disponible con PostgreSQL (C6)"
        )

    def logout(self, request: Request) -> dict[str, Any]:
        raise HTTPException(
            501, "El cierre de sesión solo está disponible con PostgreSQL (C6)"
        )

    def me(self, actor: Actor) -> dict[str, Any]:
        return {"id": actor.id, "rol": actor.rol}

    # --- helpers originales ---
    def _require(self, user: Actor, role: str) -> None:
        if user.rol != role:
            raise HTTPException(403, "Rol no autorizado")

    def _find(self, case_id: str, user: Actor) -> Case:
        case = self.store.cases.get(case_id)
        if not case:
            raise HTTPException(404, "Expediente inexistente")
        if user.rol == "estudiante" and case.student != user.id:
            raise HTTPException(404, "Expediente inexistente")
        if user.rol == "director":
            assigned = self.career_directors.get(case.career)
            if assigned is not None and assigned != user.id:
                raise HTTPException(404, "Expediente inexistente")
        if user.rol == "senescyt":
            raise HTTPException(403, "El acceso externo es solo de depósito")
        return case

    def _view(self, case: Case, user: Actor) -> dict[str, Any]:
        result: dict[str, Any] = dict(
            id=case.id,
            career=case.career,
            state=case.state,
            reason=case.reason,
            appointment=case.appointment,
        )
        if user.rol == "uar":
            result.update(
                student=case.student,
                documents=case.documents,
                history=case.history,
                recipient=case.recipient,
                delivery_certificate=case.delivery_certificate,
            )
        return result

    # --- operaciones ---
    def create_case(self, user: Actor, data: Any) -> dict[str, Any]:
        self._require(user, "estudiante")
        with self.store.lock:
            case = Case(id=uid(), student=user.id, career=data.career)
            self.store.cases[case.id] = case
            self.store.event(case, user.id, "solicitud", carrera=data.career)
            return self._view(case, user)

    def get_case(self, user: Actor, case_id: str) -> dict[str, Any]:
        with self.store.lock:
            return self._view(self._find(case_id, user), user)

    def review(self, user: Actor, case_id: str, stage: str, data: Any) -> dict[str, Any]:
        self._require(user, "director" if stage == "curricular" else "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            expected = "SOLICITADO" if stage == "curricular" else "CURRICULO_APROBADO"
            if case.state != expected:
                raise HTTPException(409, "Transición inválida")
            if not data.approved and not data.reason.strip():
                raise HTTPException(422, "Indique el impedimento")
            case.state = (
                "CURRICULO_APROBADO" if stage == "curricular" else "EN_LEGALIZACION"
            ) if data.approved else "DETENIDO"
            case.reason = data.reason
            case.detained_stage = None if data.approved else stage
            self.store.event(
                case, user.id, stage, approved=data.approved, reason=data.reason
            )
            return self._view(case, user)

    def resubmit_case(self, user: Actor, case_id: str) -> dict[str, Any]:
        if user.rol != "estudiante":
            raise HTTPException(403, "Rol no autorizado")
        with self.store.lock:
            case = self._find(case_id, user)
            if case.state != "DETENIDO":
                raise HTTPException(409, "El expediente no está detenido")
            if case.detained_stage not in ("curricular", "uar"):
                raise HTTPException(409, "El expediente no tiene un impedimento registrado")
            stage = case.detained_stage
            case.state = (
                "SOLICITADO" if stage == "curricular" else "CURRICULO_APROBADO"
            )
            case.reason = ""
            case.detained_stage = None
            self.store.event(case, user.id, "reingreso", etapa=stage)
            return self._view(case, user)

    def upload_document(self, user: Actor, case_id: str, data: Any) -> dict[str, Any]:
        if user.rol not in ("uar", "senescyt"):
            raise HTTPException(403, "Carga no autorizada")
        if (user.rol == "senescyt") != (data.kind == "resolucion"):
            raise HTTPException(403, "Tipo de documento no autorizado")
        content = data.content.encode("utf-8")
        with self.store.lock:
            case = self.store.cases.get(case_id)
            if not case:
                raise HTTPException(404, "Expediente inexistente")
            if case.state != "EN_LEGALIZACION":
                raise HTTPException(409, "Estado no habilitado")
            doc = self.store.document(content, data.kind)
            if any(
                d["kind"] == doc["kind"] and d["sha256"] == doc["sha256"]
                for d in case.documents
            ):
                raise HTTPException(409, "Documento duplicado")
            if data.kind == "resolucion":
                from .modules.criptografia.verificacion import verify_document

                try:
                    verification = verify_document(
                        content,
                        data.expected_hash,
                        profile=data.profile,
                        signature_status=data.signature_status,
                        issuer=data.issuer,
                        certificate_status=data.certificate_status,
                    )
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                doc["estado_verificacion"] = verification.status
                doc["detalle_verificacion"] = verification.to_dict()
                if not verification.valid:
                    doc["profile"] = data.profile
                    case.documents.append(doc)
                    self.store.event(
                        case,
                        user.id,
                        "verificacion_fallida",
                        kind=data.kind,
                        document_id=doc["id"],
                        estado=verification.status,
                        perfil=data.profile,
                        razon=verification.reason,
                    )
                    if verification.status == "FALLIDA":
                        raise HTTPException(422, verification.reason)
                    self.store.event(
                        case,
                        user.id,
                        "deposito",
                        kind=data.kind,
                        document_id=doc["id"],
                    )
                    return {
                        "document": doc,
                        "state": case.state,
                        "verification": verification.to_dict(),
                        "demo": True,
                    }
            case.documents.append(doc)
            if data.kind == "resolucion":
                case.state = "PENDIENTE_CONFIRMACION_DEMO"
            self.store.event(
                case, user.id, "deposito", kind=data.kind, document_id=doc["id"]
            )
            return {"document": doc, "state": case.state, "demo": True}

    def confirm(self, user: Actor, case_id: str) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            if case.state != "PENDIENTE_CONFIRMACION_DEMO":
                raise HTTPException(409, "Falta verificación de prueba")
            resolutions = [
                doc for doc in case.documents
                if doc["kind"] == "resolucion"
            ]
            if not resolutions or resolutions[-1].get("estado_verificacion") != "VALIDA":
                raise HTTPException(
                    409,
                    "La verificación no es válida; se bloquea el aviso",
                )
            case.state = "LISTO_PARA_RETIRO"
            self.store.event(case, user.id, "confirmacion_demo")
            self.store.event(case, "sistema", "aviso_simulado", canal="simulado")
            return self._view(case, user)

    def add_slot(self, user: Actor, data: Any) -> dict[str, Any]:
        self._require(user, "uar")
        if data.starts_at.tzinfo is None or data.starts_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Indique fecha futura con zona horaria")
        local_start = data.starts_at.astimezone(ECUADOR)
        local_end = local_start + timedelta(minutes=data.duration_minutes)
        if local_start.weekday() >= 5:
            raise HTTPException(422, "No se ofrecen turnos en fin de semana")
        if local_start.date() in NATIONAL_HOLIDAYS_2027:
            raise HTTPException(422, "La fecha es feriado nacional")
        if (local_start.date(), data.site) in self.store.closures:
            raise HTTPException(422, "La sede está cerrada en esa fecha")
        if (
            local_start.time() < time(7, 0)
            or local_end.time() > time(16, 0)
            or local_end.date() != local_start.date()
        ):
            raise HTTPException(422, "El turno completo debe estar entre 07:00 y 16:00")
        with self.store.lock:
            if data.id in self.store.slots:
                raise HTTPException(409, "Cupo existente")
            self.store.slots[data.id] = dict(**data.model_dump(), case_id=None)
            return data.model_dump()

    def add_closure(self, user: Actor, data: Any) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            self.store.closures[(data.day, data.site)] = data.reason
        return {"day": data.day, "site": data.site, "reason": data.reason}

    def list_slots(self, user: Actor) -> list[dict[str, Any]]:
        if user.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Acceso denegado")
        with self.store.lock:
            return [
                {
                    "id": s["id"],
                    "site": s["site"],
                    "starts_at": s["starts_at"].astimezone(timezone.utc),
                    "duration_minutes": s["duration_minutes"],
                }
                for s in self.store.slots.values()
                if s["case_id"] is None
                and s["starts_at"] > datetime.now(timezone.utc)
                and (
                    s["starts_at"].astimezone(ECUADOR).date(),
                    s["site"],
                )
                not in self.store.closures
            ]

    def book(self, user: Actor, case_id: str, data: Any) -> dict[str, Any]:
        if user.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Acceso denegado")
        with self.store.lock:
            case = self._find(case_id, user)
            if case.state not in ("LISTO_PARA_RETIRO", "TURNO_AGENDADO"):
                raise HTTPException(409, "Título no disponible")
            slot = self.store.slots.get(data.slot_id)
            # Mismo cupo activo: idempotente (igual que PostgreSQL), sin evento nuevo.
            if (
                slot is not None
                and case.appointment == data.slot_id
                and slot["case_id"] == case.id
            ):
                return self._view(case, user)
            if case.appointment and not data.reason.strip():
                raise HTTPException(422, "El reagendamiento requiere motivo")
            if (
                not slot
                or slot["case_id"] is not None
                or slot["starts_at"] <= datetime.now(timezone.utc)
            ):
                raise HTTPException(409, "Cupo no disponible")
            local_start = slot["starts_at"].astimezone(ECUADOR)
            if (
                local_start.weekday() >= 5
                or local_start.date() in NATIONAL_HOLIDAYS_2027
            ):
                raise HTTPException(409, "La fecha no admite citas")
            if (local_start.date(), slot["site"]) in self.store.closures:
                raise HTTPException(409, "La sede está cerrada en esa fecha")
            previous = case.appointment
            if previous:
                self.store.slots[previous]["case_id"] = None
            slot["case_id"] = case.id
            case.appointment = data.slot_id
            case.state = "TURNO_AGENDADO"
            self.store.event(
                case,
                user.id,
                "cita",
                anterior=previous,
                nueva=data.slot_id,
                motivo=data.reason,
            )
            return self._view(case, user)

    def deliver(self, user: Actor, case_id: str, data: Any) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            if case.state != "TURNO_AGENDADO" or not data.identity_checked:
                motivo = (data.reason or "").strip() or (
                    "Cotejo de identidad no confirmado"
                    if not data.identity_checked
                    else "Expediente no está en TURNO_AGENDADO"
                )
                self.store.event(
                    case,
                    user.id,
                    "entrega_rechazada",
                    recipient=data.recipient,
                    reason=motivo,
                )
                raise HTTPException(409, "Se requiere turno e identidad verificada")
            case.recipient = data.recipient
            case.state = (
                "PENDIENTE_CONSTANCIA_ENTREGA"
                if data.recipient == "familiar"
                else "ENTREGADO"
            )
            case.appointment = None
            self.store.event(case, user.id, "entrega", recipient=data.recipient)
            return self._view(case, user)

    def upload_delivery_certificate(
        self, user: Actor, case_id: str, data: Any
    ) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            if (
                case.state != "PENDIENTE_CONSTANCIA_ENTREGA"
                or case.recipient != "familiar"
            ):
                raise HTTPException(
                    409, "La constancia solo se carga tras un retiro por familiar"
                )
            content = data.content.encode("utf-8")
            certificate = self.store.document(content, "constancia_entrega")
            certificate["file_name"] = data.file_name
            certificate["media_type"] = data.media_type
            case.delivery_certificate = certificate
            case.state = "ENTREGADO"
            self.store.event(
                case,
                user.id,
                "constancia_entrega_cargada",
                document_id=certificate["id"],
            )
            return {"document": certificate, "state": case.state, "demo": True}

    def assign_director(self, user: Actor, career_name: str, data: Any) -> dict[str, Any]:
        self._require(user, "uar")
        self.career_directors[career_name] = str(data.director_id)
        return {"career": career_name, "director_id": str(data.director_id)}

    def upsert_site(self, user: Actor, data: Any) -> dict[str, Any]:
        self._require(user, "uar")
        return data.model_dump()

    def create_calendar_version(self, user: Actor, data: Any) -> dict[str, Any]:
        raise HTTPException(
            501, "La administración de calendario solo está disponible con PostgreSQL"
        )

    def publish_calendar_version(self, user: Actor, version_id: str) -> dict[str, Any]:
        raise HTTPException(
            501, "La administración de calendario solo está disponible con PostgreSQL"
        )

    def health(self) -> dict[str, Any]:
        return {"status": "ok", "mode": "demo"}
