"""API local de demostración. Las cabeceras de identidad NO autentican usuarios."""
from datetime import date, datetime, time, timedelta
import os
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field

from .clock import utc_now
from .domain import (
    ALLOWED_HASH_ALGORITHMS,
    ALLOWED_SIGNATURE_ALGORITHMS,
    POST_RESOLUTION_STATES,
    PROVISIONAL_WATERMARK,
    Case,
    Store,
    demo_verify,
    uid,
)

app = FastAPI(
    title="Títulos ESPE — prototipo",
    version="0.2.0",
    description="Identidades y verificación simuladas. Solo para desarrollo local.",
)
store = Store()
ECUADOR = ZoneInfo("America/Guayaquil")
# Calendario nacional conocido para 2027 (Ministerio de Producción 2025-2030).
# UAR puede agregar cierres locales o institucionales desde /calendar/closures.
NATIONAL_HOLIDAYS_2027 = {
    date(2027, 1, 1), date(2027, 2, 8), date(2027, 2, 9),
    date(2027, 3, 26), date(2027, 4, 30), date(2027, 5, 24),
    date(2027, 8, 9), date(2027, 10, 8), date(2027, 11, 1),
    date(2027, 11, 2), date(2027, 12, 25),
}


class Actor(BaseModel):
    id: str
    role: Literal["estudiante", "director", "uar", "senescyt"]


def actor(
    x_demo_user: Annotated[str, Header()],
    x_demo_role: Annotated[Literal["estudiante", "director", "uar", "senescyt"], Header()],
):
    return Actor(id=x_demo_user, role=x_demo_role)


Current = Annotated[Actor, Depends(actor)]


def require(user: Actor, role: str) -> None:
    if user.role != role:
        raise HTTPException(403, "Rol no autorizado")


def find(case_id: str, user: Actor) -> Case:
    case = store.cases.get(case_id)
    if not case:
        raise HTTPException(404, "Expediente inexistente")
    if user.role == "estudiante" and case.student != user.id:
        raise HTTPException(404, "Expediente inexistente")
    if user.role == "senescyt":
        raise HTTPException(403, "El acceso externo es solo de depósito")
    return case


def view(case: Case, user: Actor) -> dict:
    result = {
        "id": case.id,
        "career": case.career,
        "state": case.state,
        "reason": case.reason,
        "appointment": case.appointment,
        "issued_at": case.issued_at,
        "provisional_available": case.state == "EN_LEGALIZACION",
    }
    if user.role == "uar":
        result.update(
            student=case.student,
            documents=case.documents,
            history=case.history,
            recipient=case.recipient,
            delivery_certificate=case.delivery_certificate,
            verification=case.verification,
            detained_stage=case.detained_stage,
        )
    return result


class Request(BaseModel):
    career: str = Field(min_length=1, max_length=120)


class Decision(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)


class Resubmission(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class Upload(BaseModel):
    kind: Literal["certificado", "libro", "acta", "nomina", "resolucion"]
    content: str = Field(min_length=1, max_length=1000000)
    expected_hash: str = Field(default="", max_length=96)
    profile_id: str | None = Field(default=None, max_length=80)
    revocation_status: Literal["good", "revoked", "unknown", "unavailable"] = "good"


class CryptoProfileCreate(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    version: int = Field(ge=1)
    hash_algorithm: str = Field(min_length=1, max_length=32)
    signature_algorithm: str = Field(min_length=1, max_length=32)
    fail_closed_ocsp: bool = True


class Slot(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    site: str = Field(min_length=1, max_length=120)
    starts_at: datetime
    duration_minutes: int = Field(default=60, ge=15, le=240)


class Booking(BaseModel):
    slot_id: str
    reason: str = Field(default="", max_length=500)


class Delivery(BaseModel):
    identity_checked: bool
    recipient: Literal["estudiante", "familiar"] = "estudiante"


class Closure(BaseModel):
    day: date
    site: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=200)


class DeliveryCertificate(BaseModel):
    content: str = Field(min_length=1, max_length=1000000)
    file_name: str = Field(min_length=1, max_length=180)
    media_type: Literal["application/pdf"] = "application/pdf"


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mode": "demo",
        "active_crypto_profile": store.active_profile()["id"],
    }


@app.post("/cases", status_code=201)
def create(data: Request, user: Current):
    require(user, "estudiante")
    with store.lock:
        case = Case(id=uid(), student=user.id, career=data.career)
        store.cases[case.id] = case
        store.event(case, user.id, "solicitud", role=user.role)
        return view(case, user)


@app.get("/cases/{case_id}")
def get_case(case_id: str, user: Current):
    with store.lock:
        return view(find(case_id, user), user)


@app.get("/cases/{case_id}/provisional-copy")
def provisional_copy(case_id: str, user: Current, response: Response):
    if user.role not in ("estudiante", "uar"):
        raise HTTPException(403, "Acceso denegado")
    response.headers["Cache-Control"] = "no-store"
    with store.lock:
        case = find(case_id, user)
        if case.state in POST_RESOLUTION_STATES:
            store.audit(
                actor=user.id,
                role=user.role,
                action="copia_provisional_bloqueada",
                case_id=case.id,
                state=case.state,
            )
            raise HTTPException(
                410,
                "Copia provisional revocada tras recepción oficial",
                headers={"Cache-Control": "no-store"},
            )
        if case.state != "EN_LEGALIZACION":
            raise HTTPException(
                409,
                "Copia provisional aún no disponible",
                headers={"Cache-Control": "no-store"},
            )
        store.audit(
            actor=user.id,
            role=user.role,
            action="copia_provisional_consultada",
            case_id=case.id,
        )
        return {
            "case_id": case.id,
            "career": case.career,
            "state": case.state,
            "watermark": PROVISIONAL_WATERMARK,
            "watermark_every_page": True,
            "demo": True,
        }


@app.post("/cases/{case_id}/review/{stage}")
def review(case_id: str, stage: Literal["curricular", "uar"], data: Decision, user: Current):
    require(user, "director" if stage == "curricular" else "uar")
    with store.lock:
        case = find(case_id, user)
        expected = "SOLICITADO" if stage == "curricular" else "CURRICULO_APROBADO"
        if case.state != expected:
            raise HTTPException(409, "Transición inválida")
        if not data.approved and not data.reason.strip():
            raise HTTPException(422, "Indique el impedimento")
        if data.approved:
            case.state = "CURRICULO_APROBADO" if stage == "curricular" else "EN_LEGALIZACION"
            case.detained_stage = None
            if stage == "uar":
                case.uar_reviewer = user.id
        else:
            case.state = "DETENIDO"
            case.detained_stage = stage
        case.reason = data.reason
        store.event(case, user.id, stage, role=user.role, approved=data.approved)
        return view(case, user)


@app.post("/cases/{case_id}/resubmit")
def resubmit(case_id: str, data: Resubmission, user: Current):
    require(user, "estudiante")
    with store.lock:
        case = find(case_id, user)
        if case.state != "DETENIDO":
            raise HTTPException(409, "El expediente no tiene impedimentos pendientes")
        resume_state = "SOLICITADO" if case.detained_stage == "curricular" else "CURRICULO_APROBADO"
        previous_stage = case.detained_stage
        case.state = resume_state
        case.reason = ""
        case.detained_stage = None
        store.event(
            case,
            user.id,
            "subsanacion",
            role=user.role,
            stage=previous_stage,
            note=data.note,
        )
        return view(case, user)


@app.post("/cases/{case_id}/documents", status_code=201)
def upload(case_id: str, data: Upload, user: Current):
    if user.role not in ("uar", "senescyt"):
        raise HTTPException(403, "Carga no autorizada")
    if (user.role == "senescyt") != (data.kind == "resolucion"):
        raise HTTPException(403, "Tipo de documento no autorizado")
    content = data.content.encode("utf-8")
    with store.lock:
        case = store.cases.get(case_id)
        if not case:
            raise HTTPException(404, "Expediente inexistente")
        allowed_states = (
            ("EN_LEGALIZACION", "VERIFICACION_FALLIDA", "VERIFICACION_PENDIENTE_REVOCACION")
            if data.kind == "resolucion"
            else ("EN_LEGALIZACION",)
        )
        if case.state not in allowed_states:
            raise HTTPException(409, "Estado no habilitado")
        active_profile = store.active_profile()
        if data.profile_id and data.profile_id != active_profile["id"]:
            store.audit(
                actor=user.id,
                role=user.role,
                action="perfil_cripto_rechazado",
                case_id=case.id,
                requested_profile=data.profile_id,
                active_profile=active_profile["id"],
            )
            raise HTTPException(422, "Perfil criptográfico no activo o degradación rechazada")
        doc = store.document(
            content,
            data.kind,
            hash_algorithm=active_profile["hash_algorithm"],
            profile_id=active_profile["id"],
        )
        if any(d["kind"] == doc["kind"] and d["digest"] == doc["digest"] for d in case.documents):
            raise HTTPException(409, "Documento duplicado")
        verification = None
        if data.kind == "resolucion":
            verification = demo_verify(
                doc,
                data.expected_hash,
                profile=active_profile,
                revocation_status=data.revocation_status,
            )
            doc["verification"] = verification
            case.verification = verification
            if verification["status"] == "FALLIDA":
                case.state = "VERIFICACION_FALLIDA"
                store.event(
                    case,
                    user.id,
                    "verificacion_fallida",
                    role=user.role,
                    profile_id=active_profile["id"],
                    detail=verification["detail"],
                )
                raise HTTPException(422, verification["detail"])
            case.issued_at = case.issued_at or utc_now().isoformat()
            case.documents.append(doc)
            if verification["status"] == "PENDIENTE_REVOCACION":
                case.state = "VERIFICACION_PENDIENTE_REVOCACION"
                store.event(
                    case,
                    user.id,
                    "verificacion_pendiente_revocacion",
                    role=user.role,
                    document_id=doc["id"],
                    profile_id=active_profile["id"],
                )
                return {"document": doc, "state": case.state, "verification": verification, "demo": True}
            case.state = "PENDIENTE_CONFIRMACION_DEMO"
        else:
            case.documents.append(doc)
        store.event(
            case,
            user.id,
            "deposito",
            role=user.role,
            kind=data.kind,
            document_id=doc["id"],
            profile_id=active_profile["id"],
        )
        payload = {"document": doc, "state": case.state, "demo": True}
        if verification is not None:
            payload["verification"] = verification
        return payload


@app.get("/cases/{case_id}/documents/{document_id}/verify")
def verify_historical_document(case_id: str, document_id: str, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        doc = next((d for d in case.documents if d["id"] == document_id), None)
        if not doc:
            raise HTTPException(404, "Documento inexistente")
        profile = store.crypto_profiles.get(doc.get("profile_id") or "")
        if not profile:
            raise HTTPException(404, "Perfil criptográfico histórico inexistente")
        result = demo_verify(doc, doc.get("digest") or doc["sha256"], profile=profile)
        return {
            "document_id": doc["id"],
            "profile_id": profile["id"],
            "profile_status": profile["status"],
            "verification": result,
        }


@app.post("/cases/{case_id}/confirm")
def confirm(case_id: str, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        if case.state != "PENDIENTE_CONFIRMACION_DEMO" or not case.verification or case.verification["status"] != "VALIDA":
            raise HTTPException(409, "Falta verificación de prueba")
        if os.getenv("ENFORCE_DUAL_UAR", "0") == "1" and case.uar_reviewer == user.id:
            raise HTTPException(403, "Se requiere un segundo funcionario UAR para confirmar")
        case.state = "LISTO_PARA_RETIRO"
        store.event(case, user.id, "confirmacion_demo", role=user.role)
        # Punto de integración del servicio de notificaciones, sin envío externo.
        store.event(case, "sistema", "aviso_simulado", role="sistema")
        return view(case, user)


@app.get("/crypto-profiles")
def list_crypto_profiles(user: Current):
    if user.role == "senescyt":
        raise HTTPException(403, "El acceso externo es solo de depósito")
    with store.lock:
        return {
            "active_profile_id": store.active_profile()["id"],
            "profiles": list(store.crypto_profiles.values()),
        }


@app.post("/crypto-profiles", status_code=201)
def create_crypto_profile(data: CryptoProfileCreate, user: Current):
    require(user, "uar")
    if data.hash_algorithm not in ALLOWED_HASH_ALGORITHMS:
        raise HTTPException(422, f"Algoritmo hash no permitido: {data.hash_algorithm}")
    if data.signature_algorithm not in ALLOWED_SIGNATURE_ALGORITHMS:
        raise HTTPException(422, f"Algoritmo de firma no permitido: {data.signature_algorithm}")
    with store.lock:
        if data.id in store.crypto_profiles:
            raise HTTPException(409, "Perfil criptográfico existente")
        profile = {
            "id": data.id,
            "version": data.version,
            "hash_algorithm": data.hash_algorithm,
            "signature_algorithm": data.signature_algorithm,
            "fail_closed_ocsp": data.fail_closed_ocsp,
            "status": "draft",
            "proposed_by": user.id,
            "approved_by": None,
            "activated_at": None,
        }
        store.crypto_profiles[profile["id"]] = profile
        store.audit(
            actor=user.id,
            role=user.role,
            action="perfil_cripto_propuesto",
            profile_id=profile["id"],
            hash_algorithm=profile["hash_algorithm"],
            signature_algorithm=profile["signature_algorithm"],
        )
        return profile


@app.post("/crypto-profiles/{profile_id}/activate")
def activate_crypto_profile(profile_id: str, user: Current):
    require(user, "uar")
    with store.lock:
        profile = store.crypto_profiles.get(profile_id)
        if not profile:
            raise HTTPException(404, "Perfil criptográfico inexistente")
        if profile["status"] == "active":
            raise HTTPException(409, "El perfil ya está activo")
        if profile["status"] == "revoked":
            raise HTTPException(409, "No se puede reactivar un perfil revocado")
        if profile["proposed_by"] == user.id:
            raise HTTPException(403, "Aprobación dual requerida: otro funcionario UAR debe activar el perfil")
        previous = store.active_profile()
        previous["status"] = "deprecated"
        profile["status"] = "active"
        profile["approved_by"] = user.id
        profile["activated_at"] = utc_now().isoformat()
        store.audit(
            actor=user.id,
            role=user.role,
            action="perfil_cripto_activado",
            profile_id=profile["id"],
            previous_profile_id=previous["id"],
        )
        return profile


@app.get("/audit/verify")
def verify_audit(user: Current):
    require(user, "uar")
    with store.lock:
        return store.verify_audit_chain()


@app.post("/slots", status_code=201)
def add_slot(data: Slot, user: Current):
    require(user, "uar")
    if data.starts_at.tzinfo is None or data.starts_at <= utc_now():
        raise HTTPException(422, "Indique fecha futura con zona horaria")
    local_start = data.starts_at.astimezone(ECUADOR)
    local_end = local_start + timedelta(minutes=data.duration_minutes)
    if local_start.weekday() >= 5:
        raise HTTPException(422, "No se ofrecen turnos en fin de semana")
    if local_start.date() in NATIONAL_HOLIDAYS_2027:
        raise HTTPException(422, "La fecha es feriado nacional")
    if (local_start.date(), data.site) in store.closures:
        raise HTTPException(422, "La sede está cerrada en esa fecha")
    if local_start.time() < time(7, 0) or local_end.time() > time(16, 0) or local_end.date() != local_start.date():
        raise HTTPException(422, "El turno completo debe estar entre 07:00 y 16:00")
    with store.lock:
        if data.id in store.slots:
            raise HTTPException(409, "Cupo existente")
        store.slots[data.id] = dict(**data.model_dump(), case_id=None)
        return data


@app.post("/calendar/closures", status_code=201)
def add_closure(data: Closure, user: Current):
    require(user, "uar")
    with store.lock:
        store.closures[(data.day, data.site)] = data.reason
        store.audit(
            actor=user.id,
            role=user.role,
            action="cierre_calendario",
            day=data.day.isoformat(),
            site=data.site,
            reason=data.reason,
        )
    return {"day": data.day, "site": data.site, "reason": data.reason}


@app.get("/slots")
def slots(user: Current):
    if user.role not in ("estudiante", "uar"):
        raise HTTPException(403, "Acceso denegado")
    now = utc_now()
    with store.lock:
        return [
            s for s in store.slots.values()
            if s["case_id"] is None
            and s["starts_at"] > now
            and (s["starts_at"].astimezone(ECUADOR).date(), s["site"]) not in store.closures
        ]


@app.post("/cases/{case_id}/appointment")
def book(case_id: str, data: Booking, user: Current):
    if user.role not in ("estudiante", "uar"):
        raise HTTPException(403, "Acceso denegado")
    now = utc_now()
    with store.lock:
        case = find(case_id, user)
        if case.state not in ("LISTO_PARA_RETIRO", "TURNO_AGENDADO"):
            raise HTTPException(409, "Título no disponible")
        if case.appointment and not data.reason.strip():
            raise HTTPException(422, "El reagendamiento requiere motivo")
        slot = store.slots.get(data.slot_id)
        if not slot or slot["case_id"] is not None or slot["starts_at"] <= now:
            raise HTTPException(409, "Cupo no disponible")
        local_start = slot["starts_at"].astimezone(ECUADOR)
        if local_start.weekday() >= 5 or local_start.date() in NATIONAL_HOLIDAYS_2027:
            raise HTTPException(409, "La fecha no admite citas")
        if (local_start.date(), slot["site"]) in store.closures:
            raise HTTPException(409, "La sede está cerrada en esa fecha")
        previous = case.appointment
        if previous:
            store.slots[previous]["case_id"] = None
        slot["case_id"] = case.id
        case.appointment = data.slot_id
        case.state = "TURNO_AGENDADO"
        store.event(
            case,
            user.id,
            "cita",
            role=user.role,
            anterior=previous,
            nueva=data.slot_id,
            motivo=data.reason,
        )
        return view(case, user)


@app.post("/cases/{case_id}/deliver")
def deliver(case_id: str, data: Delivery, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        if case.state != "TURNO_AGENDADO" or not data.identity_checked:
            raise HTTPException(409, "Se requiere turno e identidad verificada")
        case.recipient = data.recipient
        case.state = "PENDIENTE_CONSTANCIA_ENTREGA" if data.recipient == "familiar" else "ENTREGADO"
        store.event(case, user.id, "entrega", role=user.role, recipient=data.recipient)
        return view(case, user)


@app.post("/cases/{case_id}/delivery-certificate", status_code=201)
def upload_delivery_certificate(case_id: str, data: DeliveryCertificate, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        if case.state != "PENDIENTE_CONSTANCIA_ENTREGA" or case.recipient != "familiar":
            raise HTTPException(409, "La constancia solo se carga tras un retiro por familiar")
        content = data.content.encode("utf-8")
        active_profile = store.active_profile()
        certificate = store.document(
            content,
            "constancia_entrega",
            hash_algorithm=active_profile["hash_algorithm"],
            profile_id=active_profile["id"],
        )
        certificate["file_name"] = data.file_name
        certificate["media_type"] = data.media_type
        case.delivery_certificate = certificate
        case.state = "ENTREGADO"
        store.event(
            case,
            user.id,
            "constancia_entrega_cargada",
            role=user.role,
            document_id=certificate["id"],
        )
        return {"document": certificate, "state": case.state, "demo": True}
