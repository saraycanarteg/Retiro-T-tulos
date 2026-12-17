"""Modelo y reglas del prototipo. Persistencia en memoria para desarrollo."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from threading import RLock
from uuid import uuid4
from datetime import date


def uid():
    return str(uuid4())


@dataclass
class Case:
    id: str
    student: str
    career: str
    state: str = "SOLICITADO"
    reason: str = ""
    documents: list = field(default_factory=list)
    appointment: str | None = None
    recipient: str | None = None
    delivery_certificate: dict | None = None
    detained_stage: str | None = None
    legalized_at: str | None = None
    delivered_at: str | None = None
    history: list = field(default_factory=list)


class Store:
    """Adaptador sustituible por el repositorio PostgreSQL de Carlos."""
    def __init__(self):
        self.cases = {}
        self.slots = {}
        self.closures = {}
        self.lock = RLock()

    def event(self, case, actor, action, **details):
        case.history.append(dict(actor=actor, action=action,
                                 at=datetime.now(timezone.utc).isoformat(), **details))

    def document(self, content, kind):
        return dict(id=uid(), kind=kind, sha256=sha256(content).hexdigest())


def demo_verify(document, expected_hash):
    """Compatibilidad: delega integridad al adaptador criptográfico de Stiven."""
    return document["sha256"] == expected_hash.lower()

