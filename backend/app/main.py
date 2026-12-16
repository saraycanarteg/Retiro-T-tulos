"""API local de demostración. Las cabeceras de identidad NO autentican usuarios."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .domain import Case, Store, demo_verify, uid

app = FastAPI(title="Títulos ESPE — prototipo", version="0.1.0",
              description="Identidades y verificación simuladas. Solo para desarrollo local.")
store = Store()
ECUADOR = ZoneInfo("America/Guayaquil")
# Calendario nacional conocido para 2027. UAR puede agregar cierres locales
# o institucionales en el prototipo desde /calendar/closures.
NATIONAL_HOLIDAYS_2027 = {
    date(2027, 1, 1), date(2027, 2, 8), date(2027, 2, 9),
    date(2027, 3, 26), date(2027, 4, 30), date(2027, 5, 24),
    date(2027, 8, 9), date(2027, 10, 8), date(2027, 11, 1),
    date(2027, 11, 2), date(2027, 12, 25),
}


class Actor(BaseModel):
    id: str
    role: Literal["estudiante", "director", "uar", "senescyt"]


def actor(x_demo_user: Annotated[str, Header()],
          x_demo_role: Annotated[Literal["estudiante", "director", "uar", "senescyt"], Header()]):
    return Actor(id=x_demo_user, role=x_demo_role)


Current = Annotated[Actor, Depends(actor)]


def require(user, role):
    if user.role != role:
        raise HTTPException(403, "Rol no autorizado")


def find(case_id, user):
    case = store.cases.get(case_id)
    if not case:
        raise HTTPException(404, "Expediente inexistente")
    if user.role == "estudiante" and case.student != user.id:
        raise HTTPException(404, "Expediente inexistente")
    if user.role == "senescyt":
        raise HTTPException(403, "El acceso externo es solo de depósito")
    return case


def view(case, user):
    result = dict(id=case.id, career=case.career, state=case.state, reason=case.reason,
                  appointment=case.appointment)
    if user.role == "uar":
        result.update(student=case.student, documents=case.documents, history=case.history,
                      recipient=case.recipient, delivery_certificate=case.delivery_certificate)
    return result


class Request(BaseModel):
    career: str = Field(min_length=1, max_length=120)


class Decision(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)


class Upload(BaseModel):
    kind: Literal["certificado", "libro", "acta", "nomina", "resolucion"]
    content: str = Field(min_length=1, max_length=1000000)
    expected_hash: str = Field(default="", max_length=64)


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
    return {"status": "ok", "mode": "demo"}


@app.post("/cases", status_code=201)
def create(data: Request, user: Current):
    require(user, "estudiante")
    with store.lock:
        case = Case(id=uid(), student=user.id, career=data.career)
        store.cases[case.id] = case
        store.event(case, user.id, "solicitud")
        return view(case, user)


@app.get("/cases/{case_id}")
def get_case(case_id: str, user: Current):
    with store.lock:
        return view(find(case_id, user), user)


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
        case.state = ("CURRICULO_APROBADO" if stage == "curricular" else "EN_LEGALIZACION") if data.approved else "DETENIDO"
        case.reason = data.reason
        store.event(case, user.id, stage, approved=data.approved)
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
        if case.state != "EN_LEGALIZACION":
            raise HTTPException(409, "Estado no habilitado")
        doc = store.document(content, data.kind)
        if any(d["kind"] == doc["kind"] and d["sha256"] == doc["sha256"] for d in case.documents):
            raise HTTPException(409, "Documento duplicado")
        if data.kind == "resolucion":
            if not demo_verify(doc, data.expected_hash):
                raise HTTPException(422, "Hash no coincide")
        case.documents.append(doc)
        if data.kind == "resolucion":
            case.state = "PENDIENTE_CONFIRMACION_DEMO"
        store.event(case, user.id, "deposito", kind=data.kind, document_id=doc["id"])
        return {"document": doc, "state": case.state, "demo": True}


@app.post("/cases/{case_id}/confirm")
def confirm(case_id: str, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        if case.state != "PENDIENTE_CONFIRMACION_DEMO":
            raise HTTPException(409, "Falta verificación de prueba")
        case.state = "LISTO_PARA_RETIRO"
        store.event(case, user.id, "confirmacion_demo")
        # Punto de integración del servicio de notificaciones, sin envío externo.
        store.event(case, "sistema", "aviso_simulado")
        return view(case, user)


@app.post("/slots", status_code=201)
def add_slot(data: Slot, user: Current):
    require(user, "uar")
    if data.starts_at.tzinfo is None or data.starts_at <= datetime.now(timezone.utc):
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
    return {"day": data.day, "site": data.site, "reason": data.reason}


@app.get("/slots")
def slots(user: Current):
    if user.role not in ("estudiante", "uar"):
        raise HTTPException(403, "Acceso denegado")
    with store.lock:
        return [s for s in store.slots.values() if s["case_id"] is None
                and s["starts_at"] > datetime.now(timezone.utc)
                and (s["starts_at"].astimezone(ECUADOR).date(), s["site"]) not in store.closures]


@app.post("/cases/{case_id}/appointment")
def book(case_id: str, data: Booking, user: Current):
    if user.role not in ("estudiante", "uar"):
        raise HTTPException(403, "Acceso denegado")
    with store.lock:
        case = find(case_id, user)
        if case.state not in ("LISTO_PARA_RETIRO", "TURNO_AGENDADO"):
            raise HTTPException(409, "Título no disponible")
        if case.appointment and not data.reason.strip():
            raise HTTPException(422, "El reagendamiento requiere motivo")
        slot = store.slots.get(data.slot_id)
        if not slot or slot["case_id"] is not None or slot["starts_at"] <= datetime.now(timezone.utc):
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
        store.event(case, user.id, "cita", anterior=previous, nueva=data.slot_id, motivo=data.reason)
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
        store.event(case, user.id, "entrega", recipient=data.recipient)
        return view(case, user)


@app.post("/cases/{case_id}/delivery-certificate", status_code=201)
def upload_delivery_certificate(case_id: str, data: DeliveryCertificate, user: Current):
    require(user, "uar")
    with store.lock:
        case = find(case_id, user)
        if case.state != "PENDIENTE_CONSTANCIA_ENTREGA" or case.recipient != "familiar":
            raise HTTPException(409, "La constancia solo se carga tras un retiro por familiar")
        content = data.content.encode("utf-8")
        certificate = store.document(content, "constancia_entrega")
        certificate["file_name"] = data.file_name
        certificate["media_type"] = data.media_type
        case.delivery_certificate = certificate
        case.state = "ENTREGADO"
        store.event(case, user.id, "constancia_entrega_cargada", document_id=certificate["id"])
        return {"document": certificate, "state": case.state, "demo": True}

