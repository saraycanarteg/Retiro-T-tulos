"""API del prototipo de emisión y retiro de títulos.

`app` usa el backend en memoria (modo demo/pruebas). `create_app(database_url)`
construye la misma API sobre PostgreSQL con sesiones, RBAC, auditoría y agenda
versionada (C6).
"""
import os
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Response
from fastapi import Request as FastAPIRequest
from pydantic import BaseModel, Field

from .domain import Store
from .memory_backend import MemoryBackend
from .modules.identidad.authz import Actor
from .pg_backend import COOKIE_NAME, PostgresBackend

store = Store()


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


class LoginRequest(BaseModel):
    usuario: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


def _cookie_secure() -> bool:
    return os.getenv("ESPE_COOKIE_SECURE", "0") == "1"


def create_app(database_url: str | None = None):
    effective_url = database_url if database_url is not None else os.getenv("RETIRO_DB_URL")
    backend = PostgresBackend(effective_url) if effective_url else MemoryBackend(store)
    application = FastAPI(
        title="Títulos ESPE — prototipo",
        version="0.3.0",
        description=(
            "API de emisión y retiro de títulos. Modo memoria para demo/pruebas; "
            "con DATABASE_URL usa PostgreSQL, sesiones, RBAC, auditoría y agenda."
        ),
    )
    application.state.backend = backend

    def current_actor(request: FastAPIRequest) -> Actor:
        return request.app.state.backend.authenticate(request)

    Current = Annotated[Actor, Depends(current_actor)]

    @application.get("/health")
    def health():
        return backend.health()

    @application.post("/auth/login")
    def login(data: LoginRequest, response: Response):
        result = backend.login(data.usuario, data.password)
        response.set_cookie(
            key=COOKIE_NAME,
            value=result["token"],
            httponly=True,
            secure=_cookie_secure(),
            samesite="lax",
            max_age=result["expires_in"],
            path="/",
        )
        return result

    @application.post("/auth/logout")
    def logout(request: FastAPIRequest, response: Response):
        result = backend.logout(request)
        response.delete_cookie(COOKIE_NAME, path="/")
        return result

    @application.get("/auth/me")
    def me(user: Current):
        return backend.me(user)

    @application.post("/cases", status_code=201)
    def create(data: Request, user: Current):
        return backend.create_case(user, data)

    @application.get("/cases/{case_id}")
    def get_case(case_id: str, user: Current):
        return backend.get_case(user, case_id)

    @application.post("/cases/{case_id}/review/{stage}")
    def review(
        case_id: str,
        stage: Literal["curricular", "uar"],
        data: Decision,
        user: Current,
    ):
        return backend.review(user, case_id, stage, data)

    @application.post("/cases/{case_id}/documents", status_code=201)
    def upload(case_id: str, data: Upload, user: Current):
        return backend.upload_document(user, case_id, data)

    @application.post("/cases/{case_id}/confirm")
    def confirm(case_id: str, user: Current):
        return backend.confirm(user, case_id)

    @application.post("/slots", status_code=201)
    def add_slot(data: Slot, user: Current):
        return backend.add_slot(user, data)

    @application.post("/calendar/closures", status_code=201)
    def add_closure(data: Closure, user: Current):
        return backend.add_closure(user, data)

    @application.get("/slots")
    def slots(user: Current):
        return backend.list_slots(user)

    @application.post("/cases/{case_id}/appointment")
    def book(case_id: str, data: Booking, user: Current):
        return backend.book(user, case_id, data)

    @application.post("/cases/{case_id}/deliver")
    def deliver(case_id: str, data: Delivery, user: Current):
        return backend.deliver(user, case_id, data)

    @application.post("/cases/{case_id}/delivery-certificate", status_code=201)
    def upload_delivery_certificate(
        case_id: str, data: DeliveryCertificate, user: Current
    ):
        return backend.upload_delivery_certificate(user, case_id, data)

    return application


app = create_app()
