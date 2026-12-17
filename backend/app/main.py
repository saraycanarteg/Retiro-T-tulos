"""API del prototipo de emisión y retiro de títulos.

`app` usa el backend en memoria (modo demo explícito). `create_app(database_url)`
o `RETIRO_DB_URL=...` construye la misma API sobre PostgreSQL con sesiones, RBAC,
auditoría, calendario versionado y agenda (C6).
"""
import base64
import os
from datetime import date, datetime, time
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi import Request as FastAPIRequest
from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator

from .domain import Store
from .memory_backend import MemoryBackend
from .modules.almacenamiento.storage import DocumentStorage
from .modules.catalogo import EstadoCES
from .modules.cripto.profiles import CryptoProfile
from .modules.cripto.verifier import SignatureBundle
from .modules.criptografia.verificacion import (
    ALLOWED_PROFILES,
    PROFILES,
    verify_document,
)
from .modules.identidad.authz import Actor
from .modules.identidad.rate_limit import client_ip_from_request
from .pg_backend import COOKIE_NAME, PostgresBackend
from .provisional_pdf import create_provisional_pdf

store = Store()


def _required_text(value: str, field: str = "campo") -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{field} no puede estar vacío")
    return value


class Request(BaseModel):
    career: str = Field(min_length=1, max_length=120)

    @field_validator("career")
    @classmethod
    def career_no_vacio(cls, value: str) -> str:
        return _required_text(value, "career")


class Decision(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)
    checked_documents: list[Literal["identidad", "historial", "acta"]] = Field(
        default_factory=list, max_length=3,
        description="Documentos cotejados por UAR cuando el expediente tiene evidencia registrada.",
    )

    @field_validator("reason")
    @classmethod
    def reason_limpio(cls, value: str) -> str:
        return value.strip()


class Resubmission(BaseModel):
    note: str = Field(
        default="",
        max_length=500,
        description="Qué corrigió el estudiante; se registra en la auditoría del expediente.",
    )

    @field_validator("note")
    @classmethod
    def note_limpia(cls, value: str) -> str:
        return value.strip()


class Upload(BaseModel):
    kind: Literal["certificado", "libro", "acta", "nomina", "resolucion"]
    content: str | None = Field(default=None, min_length=1, max_length=1000000)
    content_base64: str | None = Field(default=None, min_length=1, max_length=4000000)
    file_name: str = Field(default="", max_length=180)
    media_type: Literal["application/pdf", "text/plain"] = "text/plain"
    expected_hash: str = Field(default="", max_length=64)
    signature_bundle: SignatureBundle | None = None
    profile: str = Field(default="demo-pades-v1", max_length=64)
    signature_status: Literal["VALIDA", "FALLIDA", "PENDIENTE", "PENDIENTE_REVOCACION"] = "VALIDA"
    issuer: str = Field(default="SENESCYT_TEST", max_length=180)
    certificate_status: Literal[
        "VALIDA", "FALLIDA", "REVOCADO", "EXPIRADO", "PENDIENTE", "PENDIENTE_REVOCACION"
    ] = "VALIDA"

    @model_validator(mode="after")
    def validar_contenido(self) -> "Upload":
        if self.content is None and self.content_base64 is None:
            raise ValueError("Debe enviar content o content_base64")
        if self.content_base64 is not None:
            try:
                decoded = base64.b64decode(self.content_base64, validate=True)
            except Exception as exc:
                raise ValueError("content_base64 inválido") from exc
            if not decoded:
                raise ValueError("content_base64 no puede estar vacío")
        if self.media_type == "application/pdf" and not self.raw_bytes().startswith(b"%PDF-"):
            raise ValueError("El documento declarado como PDF no es un PDF válido (%PDF-)")
        return self

    def raw_bytes(self) -> bytes:
        if self.content_base64 is not None:
            return base64.b64decode(self.content_base64, validate=True)
        return (self.content or "").encode("utf-8")


class Slot(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    site: str = Field(min_length=1, max_length=120)
    starts_at: datetime
    duration_minutes: int = Field(default=60, ge=15, le=240)

    @field_validator("id")
    @classmethod
    def id_no_vacio(cls, value: str) -> str:
        return _required_text(value, "id")

    @field_validator("site")
    @classmethod
    def site_no_vacio(cls, value: str) -> str:
        return _required_text(value, "site")

    @field_validator("starts_at")
    @classmethod
    def starts_at_con_zona(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("starts_at debe incluir zona horaria")
        return value


class Booking(BaseModel):
    slot_id: str
    reason: str = Field(default="", max_length=500)

    @field_validator("slot_id")
    @classmethod
    def slot_id_no_vacio(cls, value: str) -> str:
        return _required_text(value, "slot_id")

    @field_validator("reason")
    @classmethod
    def reason_limpio(cls, value: str) -> str:
        return value.strip()


class AppointmentCancel(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    no_show: bool = Field(
        default=False,
        description="True registra inasistencia (solo UAR, después de la hora del turno).",
    )

    @field_validator("reason")
    @classmethod
    def reason_no_vacio(cls, value: str) -> str:
        return _required_text(value, "reason")


class Delivery(BaseModel):
    identity_checked: bool
    recipient: Literal["estudiante", "familiar"] = "estudiante"
    reason: str = Field(default="", max_length=500)

    @field_validator("reason")
    @classmethod
    def reason_limpio(cls, value: str) -> str:
        return value.strip()


class ClosurePreview(BaseModel):
    """Día y sede de un cierre que aún no se registra."""

    day: date
    site: str = Field(min_length=1, max_length=120)

    @field_validator("site")
    @classmethod
    def site_no_vacio(cls, value: str) -> str:
        return _required_text(value, "site")


class Closure(BaseModel):
    day: date
    site: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=200)
    fuente: str = Field(default="manual", min_length=1, max_length=200)

    @field_validator("site")
    @classmethod
    def site_no_vacio(cls, value: str) -> str:
        return _required_text(value, "site")

    @field_validator("reason")
    @classmethod
    def reason_no_vacio(cls, value: str) -> str:
        return _required_text(value, "reason")

    @field_validator("fuente")
    @classmethod
    def fuente_no_vacia(cls, value: str) -> str:
        return _required_text(value, "fuente")


class DeliveryCertificate(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=1000000)
    content_base64: str | None = Field(default=None, min_length=1, max_length=4000000)
    file_name: str = Field(min_length=1, max_length=180)
    media_type: Literal["application/pdf"] = "application/pdf"

    @field_validator("file_name")
    @classmethod
    def file_name_pdf(cls, value: str) -> str:
        value = _required_text(value, "file_name")
        if not value.lower().endswith(".pdf"):
            raise ValueError("file_name debe terminar en .pdf")
        return value

    @model_validator(mode="after")
    def validar_pdf(self) -> "DeliveryCertificate":
        if self.content is None and self.content_base64 is None:
            raise ValueError("Debe enviar content o content_base64")
        raw = self.raw_bytes()
        if not raw.startswith(b"%PDF-"):
            raise ValueError("La constancia debe ser un PDF válido (%PDF-)")
        return self

    def raw_bytes(self) -> bytes:
        if self.content_base64 is not None:
            try:
                return base64.b64decode(self.content_base64, validate=True)
            except Exception as exc:
                raise ValueError("content_base64 inválido") from exc
        return (self.content or "").encode("utf-8")


class LoginRequest(BaseModel):
    # Acepta el contrato del backend (`usuario`) y el del frontend (`username`).
    usuario: str = Field(
        min_length=1,
        max_length=254,
        validation_alias=AliasChoices("usuario", "username"),
        description="Usuario o correo; también se acepta el alias 'username'.",
    )
    password: str = Field(min_length=1, max_length=256)

    @field_validator("usuario")
    @classmethod
    def usuario_no_vacio(cls, value: str) -> str:
        return _required_text(value, "usuario")


class CryptoVerifyRequest(BaseModel):
    content: str = Field(min_length=1, max_length=1000000)
    expected_hash: str = Field(min_length=64, max_length=64)
    profile: str = Field(default="sha256-v1", max_length=64)
    signature_status: Literal["VALIDA", "FALLIDA", "PENDIENTE", "PENDIENTE_REVOCACION"] = "PENDIENTE"
    issuer: str = Field(default="UNKNOWN", max_length=180)
    certificate_status: Literal["VALIDA", "FALLIDA", "REVOCADO", "EXPIRADO", "PENDIENTE", "PENDIENTE_REVOCACION"] = "PENDIENTE"


class SiteConfig(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    provincia: str = Field(default="", max_length=80)
    canton: str = Field(default="", max_length=80)
    zona_horaria: str = Field(default="America/Guayaquil", max_length=64)
    hora_apertura: time = time(7, 0)
    hora_cierre: time = time(16, 0)

    @field_validator("nombre")
    @classmethod
    def nombre_no_vacio(cls, value: str) -> str:
        return _required_text(value, "nombre")

    @field_validator("provincia", "canton")
    @classmethod
    def ubicacion_limpia(cls, value: str) -> str:
        return value.strip()

    @field_validator("zona_horaria")
    @classmethod
    def zona_valida(cls, value: str) -> str:
        value = _required_text(value, "zona_horaria")
        try:
            ZoneInfo(value)
        except Exception as exc:
            raise ValueError("zona_horaria inválida") from exc
        return value

    @model_validator(mode="after")
    def horario_valido(self) -> "SiteConfig":
        if self.hora_apertura < time(7, 0) or self.hora_cierre > time(16, 0):
            raise ValueError("El horario de atención debe estar entre 07:00 y 16:00")
        if self.hora_apertura >= self.hora_cierre:
            raise ValueError("hora_apertura debe ser menor que hora_cierre")
        return self


class CareerDirector(BaseModel):
    director_id: UUID


class CareerUpsert(BaseModel):
    ces_estado: EstadoCES = Field(
        description="Estado CES: solo 'vigente' y 'no_vigente_habilitado' admiten solicitudes."
    )


class FeriadoInput(BaseModel):
    fecha: date
    tipo: Literal["nacional", "traslado", "local", "cierre_institucional"]
    ambito: Literal["nacional", "provincia", "canton", "sede"]
    provincia: str | None = Field(default=None, max_length=80)
    canton: str | None = Field(default=None, max_length=80)
    sede_id: UUID | None = None
    motivo: str = Field(min_length=1, max_length=200)
    fuente: str | None = Field(default=None, max_length=200)

    @field_validator("motivo")
    @classmethod
    def motivo_no_vacio(cls, value: str) -> str:
        return _required_text(value, "motivo")

    @field_validator("provincia", "canton", "fuente")
    @classmethod
    def opcional_limpio(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CalendarVersionCreate(BaseModel):
    anio: int = Field(ge=2020, le=2100)
    fuente: str = Field(min_length=1, max_length=200)
    feriados: list[FeriadoInput] = Field(default_factory=list)

    @field_validator("fuente")
    @classmethod
    def fuente_no_vacia(cls, value: str) -> str:
        return _required_text(value, "fuente")


def _cookie_secure() -> bool:
    # Seguro por defecto; para HTTP local explícito: ESPE_COOKIE_SECURE=0.
    return os.getenv("ESPE_COOKIE_SECURE", "1") != "0"


def create_app(
    database_url: str | None = None,
    *,
    demo: bool | None = None,
    allow_demo_auth: bool | None = None,
    storage: DocumentStorage | None = None,
    require_pki: bool | None = None,
    login_rate_limit: int | None = None,
    login_rate_window: int | None = None,
    trusted_proxy: bool | None = None,
):
    effective_url: str | None
    if demo is True:
        if database_url is not None:
            raise ValueError("demo=True no acepta database_url")
        effective_url = None
    elif demo is False:
        effective_url = (
            database_url if database_url is not None else os.getenv("RETIRO_DB_URL")
        )
        if not effective_url:
            raise RuntimeError(
                "Modo PostgreSQL requiere database_url o RETIRO_DB_URL"
            )
    else:
        effective_url = (
            database_url if database_url is not None else os.getenv("RETIRO_DB_URL")
        )
        if effective_url:
            demo = False
        elif os.getenv("ESPE_DEMO_MODE", "0") == "1":
            demo = True
            effective_url = None
        else:
            raise RuntimeError(
                "Configure RETIRO_DB_URL (PostgreSQL) o ESPE_DEMO_MODE=1 "
                "(demo en memoria sin autenticación real)"
            )

    backend = (
        PostgresBackend(
            effective_url,
            allow_demo_auth=allow_demo_auth,
            storage=storage,
            require_pki=require_pki,
            login_rate_limit=login_rate_limit,
            login_rate_window=login_rate_window,
            trusted_proxy=trusted_proxy,
        )
        if demo is False
        else MemoryBackend(store, storage=storage, require_pki=require_pki)
    )
    application = FastAPI(
        title="Títulos ESPE — prototipo",
        version="0.6.0",
        description=(
            "API de emisión y retiro de títulos. Con database_url/RETIRO_DB_URL usa "
            "PostgreSQL, sesiones, RBAC, auditoría y agenda; create_app(demo=True) "
            "o ESPE_DEMO_MODE=1 habilita el modo memoria sin autenticación real."
        ),
    )
    application.state.backend = backend

    def current_actor(request: FastAPIRequest) -> Actor:
        return request.app.state.backend.authenticate(request)

    Current = Annotated[Actor, Depends(current_actor)]

    @application.get("/health")
    def health():
        return backend.health()

    @application.get("/crypto/profiles")
    def crypto_profiles(user: Current):
        return {
            "allowed": list(ALLOWED_PROFILES),
            "profiles": [
                {
                    "name": profile.name,
                    "algorithm": profile.algorithm,
                    "requires_signature": profile.requires_signature,
                    "allowed_issuers": list(profile.allowed_issuers),
                }
                for profile in PROFILES.values()
            ],
        }

    @application.post("/crypto/verify")
    def crypto_verify(data: CryptoVerifyRequest, user: Current):
        try:
            result = verify_document(
                data.content.encode("utf-8"),
                data.expected_hash,
                profile=data.profile,
                signature_status=data.signature_status,
                issuer=data.issuer,
                certificate_status=data.certificate_status,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return result.to_dict()

    @application.post("/auth/login")
    def login(data: LoginRequest, request: FastAPIRequest, response: Response):
        client_ip = client_ip_from_request(
            request, trusted_proxy=getattr(backend, "trusted_proxy", False)
        )
        result = backend.login(data.usuario, data.password, client_ip=client_ip)
        secure = _cookie_secure()
        response.set_cookie(
            key=COOKIE_NAME,
            value=result["token"],
            httponly=True,
            secure=secure,
            samesite="lax",
            max_age=result["expires_in"],
            path="/",
        )
        return result

    @application.post("/auth/logout")
    def logout(request: FastAPIRequest, response: Response):
        result = backend.logout(request)
        secure = _cookie_secure()
        response.delete_cookie(
            COOKIE_NAME,
            path="/",
            secure=secure,
            httponly=True,
            samesite="lax",
        )
        return result

    @application.get("/auth/me")
    def me(user: Current):
        return backend.me(user)

    @application.post("/cases", status_code=201)
    def create(data: Request, user: Current):
        return backend.create_case(user, data)

    @application.get("/cases")
    def list_cases(user: Current):
        return backend.list_cases(user)

    @application.get("/cases/{case_id}")
    def get_case(case_id: str, user: Current):
        return backend.get_case(user, case_id)

    @application.get(
        "/cases/{case_id}/provisional-copy",
        response_class=Response,
        responses={
            200: {
                "description": "Copia provisional PDF con marca de agua",
                "content": {
                    "application/pdf": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def provisional_copy(case_id: str, user: Current):
        copy = backend.provisional_copy(user, case_id)
        return Response(
            content=create_provisional_pdf(copy),
            media_type="application/pdf",
            headers={
                "Cache-Control": "no-store",
                "Pragma": "no-cache",
                "Content-Disposition": f'attachment; filename="copia-provisional-{copy["case_id"]}.pdf"',
            },
        )

    @application.get("/audit/verify")
    def verify_audit(user: Current):
        return backend.verify_audit(user)

    @application.post("/cases/{case_id}/review/{stage}")
    def review(
        case_id: str,
        stage: Literal["curricular", "uar"],
        data: Decision,
        user: Current,
    ):
        return backend.review(user, case_id, stage, data)

    @application.post("/cases/{case_id}/resubmit")
    def resubmit(case_id: str, user: Current, data: Resubmission | None = None):
        return backend.resubmit_case(user, case_id, data.note if data else "")

    @application.post("/cases/{case_id}/documents", status_code=201)
    def upload(case_id: str, data: Upload, user: Current):
        return backend.upload_document(user, case_id, data)

    @application.get("/cases/{case_id}/documents/{document_id}/verify")
    def verify_document(case_id: str, document_id: str, user: Current):
        return backend.verify_stored_document(user, case_id, document_id)

    @application.post("/cases/{case_id}/documents/{document_id}/reverify")
    def reverify_document(case_id: str, document_id: str, user: Current):
        return backend.verify_stored_document(
            user, case_id, document_id, persist=True
        )

    @application.get("/cases/{case_id}/documents/{document_id}/download")
    def download_document(case_id: str, document_id: str, user: Current):
        raw, media_type, file_name, digest = backend.download_document(
            user, case_id, document_id
        )
        safe_name = (file_name or f"{document_id}.bin").replace('"', "")
        return Response(
            content=raw,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "X-Document-SHA256": digest,
                "Cache-Control": "no-store",
            },
        )

    @application.get("/crypto-profiles")
    def list_crypto_profiles(user: Current):
        return backend.list_crypto_profiles(user)

    @application.post("/crypto-profiles", status_code=201)
    def create_crypto_profile(data: CryptoProfile, user: Current):
        return backend.create_crypto_profile(user, data)

    @application.post("/crypto-profiles/{profile_id}/activate")
    def activate_crypto_profile(profile_id: str, user: Current):
        return backend.activate_crypto_profile(user, profile_id)

    @application.post("/crypto-profiles/{profile_id}/revoke")
    def revoke_crypto_profile(profile_id: str, user: Current):
        return backend.revoke_crypto_profile(user, profile_id)

    @application.post("/cases/{case_id}/confirm")
    def confirm(case_id: str, user: Current):
        return backend.confirm(user, case_id)

    @application.post("/sites")
    def upsert_site(data: SiteConfig, user: Current):
        return backend.upsert_site(user, data)

    @application.get("/careers")
    def list_careers(user: Current):
        return backend.list_careers(user)

    @application.put("/careers/{career_name}")
    def upsert_career(career_name: str, data: CareerUpsert, user: Current):
        return backend.upsert_career(user, career_name, data)

    @application.get("/directors")
    def list_directors(user: Current):
        return backend.list_directors(user)

    @application.get("/sites")
    def list_sites(user: Current):
        return backend.list_sites(user)

    @application.put("/careers/{career_name}/director")
    def assign_director(career_name: str, data: CareerDirector, user: Current):
        return backend.assign_director(user, career_name, data)

    @application.get("/calendar/versions")
    def list_calendar_versions(user: Current):
        return backend.list_calendar_versions(user)

    @application.post("/calendar/versions", status_code=201)
    def create_calendar_version(data: CalendarVersionCreate, user: Current):
        return backend.create_calendar_version(user, data)

    @application.post("/calendar/versions/{version_id}/publish")
    def publish_calendar_version(version_id: str, user: Current):
        return backend.publish_calendar_version(user, version_id)

    @application.post("/slots", status_code=201)
    def add_slot(data: Slot, user: Current):
        return backend.add_slot(user, data)

    @application.get("/calendar/closures")
    def list_closures(user: Current):
        return backend.list_closures(user)

    @application.post("/calendar/closures", status_code=201)
    def add_closure(data: Closure, user: Current):
        return backend.add_closure(user, data)

    @application.post("/calendar/closures/preview")
    def preview_closure(data: ClosurePreview, user: Current):
        """Turnos que cancelaría el cierre, sin registrarlo."""
        return backend.preview_closure(user, data)

    @application.get("/slots")
    def slots(user: Current):
        return backend.list_slots(user)

    @application.post("/cases/{case_id}/appointment")
    def book(case_id: str, data: Booking, user: Current):
        return backend.book(user, case_id, data)

    @application.post("/cases/{case_id}/appointment/cancel")
    def cancel_appointment(case_id: str, data: AppointmentCancel, user: Current):
        return backend.cancel_appointment(user, case_id, data)

    @application.post("/cases/{case_id}/deliver")
    def deliver(case_id: str, data: Delivery, user: Current):
        return backend.deliver(user, case_id, data)

    @application.post("/cases/{case_id}/delivery-certificate", status_code=201)
    def upload_delivery_certificate(
        case_id: str, data: DeliveryCertificate, user: Current
    ):
        return backend.upload_delivery_certificate(user, case_id, data)

    return application


# Aplicación demo explícita para tests en memoria y `uvicorn app.main:app`.
app = create_app(demo=True)
