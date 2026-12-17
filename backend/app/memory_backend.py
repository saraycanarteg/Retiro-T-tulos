"""Backend en memoria del prototipo (modo por defecto / pruebas sin PostgreSQL).

Replica la lógica original de main.py y conserva la API de `Store` para que los
tests existentes sigan funcionando sin base de datos.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import os
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request

from .domain import Case, Store, demo_verify, uid
from .modules.almacenamiento.storage import (
    DocumentStorage,
    StorageError,
    StorageNotFoundError,
    build_storage_from_env,
    build_storage_key,
)
from .modules.cripto.profiles import CryptoProfile
from .modules.cripto.verifier import SignatureBundle, verify_document_signature
from .modules.criptografia.emision import verify_resolution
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

    def __init__(
        self,
        store: Store,
        *,
        storage: DocumentStorage | None = None,
        require_pki: bool | None = None,
    ):
        self.store = store
        self.career_directors: dict[str, str] = {}
        self.storage = storage or build_storage_from_env()
        self.require_pki = (
            os.getenv("ESPE_REQUIRE_PKI_VERIFICATION", "0") == "1"
            if require_pki is None
            else bool(require_pki)
        )
        self.crypto_profiles: dict[str, dict[str, Any]] = {}

    # --- autenticación ---
    def authenticate(self, request: Request) -> Actor:
        user = request.headers.get(USER_HEADER)
        role = request.headers.get(ROLE_HEADER)
        if not user or role not in ROLES:
            raise HTTPException(422, "Cabeceras de demostración inválidas")
        return Actor(id=user, rol=role)

    def login(self, usuario: str, password: str, *, client_ip: str = "unknown") -> dict[str, Any]:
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

    @staticmethod
    def _slot_view(slot: dict[str, Any] | None) -> dict[str, Any] | None:
        if slot is None:
            return None
        return {
            "id": slot["id"],
            "site": slot["site"],
            "starts_at": slot["starts_at"].astimezone(timezone.utc),
            "duration_minutes": slot["duration_minutes"],
        }

    @staticmethod
    def _public_document(document: dict[str, Any]) -> dict[str, Any]:
        return {
            **{key: value for key, value in document.items() if key != "signature_bundle"},
            "has_cryptographic_signature": isinstance(document.get("signature_bundle"), dict),
        }

    def _view(self, case: Case, user: Actor) -> dict[str, Any]:
        result: dict[str, Any] = dict(
            id=case.id,
            career=case.career,
            state=case.state,
            reason=case.reason,
            appointment=case.appointment,
            appointment_slot=self._slot_view(self.store.slots.get(case.appointment)),
        )
        if user.rol == "uar":
            result.update(
                student=case.student,
                student_username=case.student,
                documents=[self._public_document(document) for document in case.documents],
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

    def list_cases(self, user: Actor) -> list[dict[str, Any]]:
        if user.rol == "senescyt":
            raise HTTPException(403, "El acceso externo es solo de depósito")
        with self.store.lock:
            cases = list(self.store.cases.values())
            if user.rol == "estudiante":
                cases = [c for c in cases if c.student == user.id]
            elif user.rol == "director":
                cases = [
                    c
                    for c in cases
                    if self.career_directors.get(c.career) in (None, user.id)
                ]
            return [self._view(c, user) for c in reversed(cases)]

    def get_case(self, user: Actor, case_id: str) -> dict[str, Any]:
        with self.store.lock:
            return self._view(self._find(case_id, user), user)

    def provisional_copy(self, user: Actor, case_id: str) -> dict[str, Any]:
        if user.rol not in ("estudiante", "uar"):
            raise HTTPException(403, "Rol no autorizado")
        with self.store.lock:
            case = self._find(case_id, user)
            if case.state in (
                "PENDIENTE_CONFIRMACION_DEMO",
                "LISTO_PARA_RETIRO",
                "TURNO_AGENDADO",
                "PENDIENTE_CONSTANCIA_ENTREGA",
                "ENTREGADO",
            ):
                raise HTTPException(
                    410,
                    "La copia provisional dejó de estar disponible al recibirse la versión legalizada",
                )
            if case.state == "DETENIDO":
                raise HTTPException(
                    409,
                    "La copia provisional no está disponible mientras el expediente esté detenido",
                )
            if case.state != "EN_LEGALIZACION":
                raise HTTPException(
                    409,
                    "La copia provisional solo está disponible durante la legalización",
                )
            return {
                "case_id": case.id,
                "career": case.career,
                "state": case.state,
                "watermark": "COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACIÓN",
                "valid_for_official_use": False,
                "issued_at": datetime.now(timezone.utc).isoformat(),
            }

    def verify_audit(self, user: Actor) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            total = sum(len(c.history) for c in self.store.cases.values())
            return {"valid": True, "total": total, "mode": "memory"}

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
        content = data.raw_bytes()
        expected_scope = "SENESCYT_MINEDEC" if data.kind == "resolucion" else "UREG"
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
            verification_dict: dict[str, Any] | None = None
            verification_status = "NO_APLICA"
            is_demo = True

            if data.signature_bundle is not None:
                is_demo = False
                entry = self.crypto_profiles.get(data.signature_bundle.profile_id)
                if entry is None:
                    self.store.event(
                        case, user.id, "verificacion_fallida",
                        kind=data.kind, reason="Perfil criptográfico inexistente",
                    )
                    raise HTTPException(422, "Perfil criptográfico inexistente")
                profile = CryptoProfile.model_validate(entry["definition"])
                result = verify_document_signature(
                    case_id=case.id,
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
                    self.store.event(
                        case, user.id, "verificacion_fallida",
                        kind=data.kind, profile_id=result.profile_id, reason=result.reason,
                    )
                    raise HTTPException(422, result.reason)
            elif data.kind == "resolucion":
                if self.require_pki:
                    raise HTTPException(
                        422,
                        "La resolución requiere firma criptográfica verificable bajo el perfil activo",
                    )
                try:
                    verification = verify_resolution(
                        content,
                        data.expected_hash,
                        profile=data.profile,
                        signature_status=data.signature_status,
                        issuer=data.issuer,
                        certificate_status=data.certificate_status,
                    )
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                verification_dict = verification.to_dict()
                verification_status = verification.status
                if verification.status == "FALLIDA":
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
                    raise HTTPException(422, verification.reason)

            version = sum(1 for d in case.documents if d["kind"] == data.kind) + 1
            storage_key = build_storage_key(
                case.id, data.kind, version, doc["sha256"], data.media_type
            )
            self.storage.put_bytes(storage_key, content, data.media_type)

            doc["storage_key"] = storage_key
            doc["file_name"] = data.file_name or f"{data.kind}-v{version}.pdf"
            doc["media_type"] = data.media_type
            doc["verification_status"] = verification_status
            doc["estado_verificacion"] = verification_status
            if verification_dict is not None:
                doc["verification"] = verification_dict
                doc["detalle_verificacion"] = verification_dict
            if data.signature_bundle is not None:
                doc["signature_bundle"] = data.signature_bundle.model_dump()

            case.documents.append(doc)
            if data.kind == "resolucion" and verification_status == "VALIDA":
                case.state = "PENDIENTE_CONFIRMACION_DEMO"
            event_type = (
                "verificacion_pendiente_revocacion"
                if verification_status == "PENDIENTE_REVOCACION"
                else "deposito"
            )
            self.store.event(
                case,
                user.id,
                event_type,
                kind=data.kind,
                document_id=doc["id"],
                verification_status=verification_status,
            )
            response: dict[str, Any] = {
                "document": self._public_document(doc),
                "state": case.state,
                "demo": is_demo,
            }
            if verification_dict is not None:
                response["verification"] = verification_dict
            return response

    def verify_stored_document(
        self, user: Actor, case_id: str, document_id: str, *, persist: bool = False
    ) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            doc = next((d for d in case.documents if d["id"] == document_id), None)
            if doc is None:
                raise HTTPException(404, "Documento inexistente")
            raw_bundle = doc.get("signature_bundle")
            if not raw_bundle:
                raise HTTPException(409, "El documento no posee firma criptográfica registrada")
            bundle = SignatureBundle.model_validate(raw_bundle)
            entry = self.crypto_profiles.get(bundle.profile_id)
            if entry is None:
                raise HTTPException(404, "Perfil criptográfico histórico inexistente")
            profile = CryptoProfile.model_validate(entry["definition"])
            try:
                content = self.storage.get_bytes(doc["storage_key"], expected_sha256=doc["sha256"])
            except StorageError as exc:
                raise HTTPException(500, str(exc)) from exc
            expected_scope = "SENESCYT_MINEDEC" if doc["kind"] == "resolucion" else "UREG"
            result = verify_document_signature(
                case_id=case.id,
                kind=doc["kind"],
                content_bytes=content,
                bundle=bundle,
                profile=profile,
                expected_role_scope=expected_scope,
                is_historical=True,
                refresh_revocation=persist,
            )
            verification = result.to_dict()
            response = {
                "document_id": document_id,
                "profile_status": profile.status,
                "historical_read": not persist,
                "verification": verification,
            }
            if persist:
                detail = dict(doc.get("detalle_verificacion") or {})
                detail.update(verification)
                doc["detalle_verificacion"] = detail
                doc["verification_status"] = result.status
                doc["estado_verificacion"] = result.status
                promoted = (
                    doc["kind"] == "resolucion"
                    and result.status == "VALIDA"
                    and case.state == "EN_LEGALIZACION"
                )
                if promoted:
                    case.state = "PENDIENTE_CONFIRMACION_DEMO"
                self.store.event(
                    case,
                    user.id,
                    "reverificacion_documento",
                    document_id=document_id,
                    kind=doc["kind"],
                    verification_status=result.status,
                    promoted_case=promoted,
                )
                response["state"] = case.state
                response["promoted_case"] = promoted
            return response

    def download_document(
        self, user: Actor, case_id: str, document_id: str
    ) -> tuple[bytes, str, str, str]:
        self._require(user, "uar")
        with self.store.lock:
            case = self._find(case_id, user)
            candidates = list(case.documents)
            if case.delivery_certificate:
                candidates.append(case.delivery_certificate)
            doc = next((d for d in candidates if d["id"] == document_id), None)
            if doc is None or not doc.get("storage_key"):
                raise HTTPException(404, "Documento inexistente")
            try:
                content = self.storage.get_bytes(doc["storage_key"], expected_sha256=doc["sha256"])
            except StorageNotFoundError as exc:
                raise HTTPException(404, "Archivo no encontrado en almacenamiento") from exc
            except StorageError as exc:
                raise HTTPException(500, str(exc)) from exc
            return (
                content,
                doc.get("media_type", "application/pdf"),
                doc.get("file_name", f"{document_id}.bin"),
                doc["sha256"],
            )

    def list_crypto_profiles(self, user: Actor) -> list[dict[str, Any]]:
        self._require(user, "uar")
        with self.store.lock:
            return [
                {
                    "profile_id": pid,
                    "version": entry["definition"]["version"],
                    "status": entry["definition"]["status"],
                    "created_by": entry["created_by"],
                    "approved_by": entry["approved_by"],
                    "definition": entry["definition"],
                }
                for pid, entry in self.crypto_profiles.items()
            ]

    def create_crypto_profile(self, user: Actor, data: CryptoProfile) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            if data.profile_id in self.crypto_profiles:
                raise HTTPException(409, "El perfil criptográfico ya existe")
            definition = data.model_dump(mode="json")
            definition["status"] = "draft"
            self.crypto_profiles[data.profile_id] = {
                "definition": definition,
                "created_by": user.id,
                "approved_by": None,
            }
            return {
                "profile_id": data.profile_id,
                "version": data.version,
                "status": "draft",
                "created_by": user.id,
                "approved_by": None,
                "definition": definition,
            }

    def activate_crypto_profile(self, user: Actor, profile_id: str) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            entry = self.crypto_profiles.get(profile_id)
            if entry is None:
                raise HTTPException(404, "Perfil criptográfico inexistente")
            status = entry["definition"]["status"]
            if status == "revoked":
                raise HTTPException(409, "No se puede activar un perfil revocado")
            if entry["created_by"] == user.id:
                raise HTTPException(
                    409, "La activación requiere aprobación dual (un segundo actor UAR)"
                )
            for other_id, other in self.crypto_profiles.items():
                if other_id != profile_id and other["definition"]["status"] == "active":
                    other["definition"]["status"] = "deprecated"
            entry["definition"]["status"] = "active"
            entry["approved_by"] = user.id
            return {
                "profile_id": profile_id,
                "version": entry["definition"]["version"],
                "status": "active",
                "created_by": entry["created_by"],
                "approved_by": user.id,
                "definition": entry["definition"],
            }

    def revoke_crypto_profile(self, user: Actor, profile_id: str) -> dict[str, Any]:
        self._require(user, "uar")
        with self.store.lock:
            entry = self.crypto_profiles.get(profile_id)
            if entry is None:
                raise HTTPException(404, "Perfil criptográfico inexistente")
            entry["definition"]["status"] = "revoked"
            return {
                "profile_id": profile_id,
                "version": entry["definition"]["version"],
                "status": "revoked",
                "created_by": entry["created_by"],
                "approved_by": entry["approved_by"],
                "definition": entry["definition"],
            }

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
                self._slot_view(s)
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
            content = data.raw_bytes()
            certificate = self.store.document(content, "constancia_entrega")
            storage_key = build_storage_key(
                case.id, "constancia_entrega", 1, certificate["sha256"], data.media_type
            )
            self.storage.put_bytes(storage_key, content, data.media_type)
            certificate["storage_key"] = storage_key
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
