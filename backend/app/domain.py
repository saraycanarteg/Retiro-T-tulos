"""Modelo y reglas del prototipo. Persistencia en memoria sustituible por PostgreSQL."""
from dataclasses import dataclass, field
from hashlib import sha256, sha384
import json
from threading import RLock
from uuid import uuid4

from .clock import utc_now

ALLOWED_HASH_ALGORITHMS = ("SHA-256", "SHA-384")
ALLOWED_SIGNATURE_ALGORITHMS = ("ECDSA-P256", "RSA-PSS-3072", "Ed25519")
GENESIS_HASH = "0" * 64
PROVISIONAL_WATERMARK = "NO OFICIAL — SIN LEGALIZACIÓN/REGISTRO SNIESE-MINEDEC"
POST_RESOLUTION_STATES = frozenset({
    "PENDIENTE_CONFIRMACION_DEMO",
    "VERIFICACION_FALLIDA",
    "VERIFICACION_PENDIENTE_REVOCACION",
    "LISTO_PARA_RETIRO",
    "TURNO_AGENDADO",
    "PENDIENTE_CONSTANCIA_ENTREGA",
    "ENTREGADO",
})


def uid() -> str:
    return str(uuid4())


def canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_digest(content: bytes, algorithm: str = "SHA-256") -> str:
    if algorithm == "SHA-256":
        return sha256(content).hexdigest()
    if algorithm == "SHA-384":
        return sha384(content).hexdigest()
    raise ValueError(f"Algoritmo hash no permitido: {algorithm}")


def default_crypto_profile() -> dict:
    return {
        "id": "espe-demo-v1",
        "version": 1,
        "hash_algorithm": "SHA-256",
        "signature_algorithm": "ECDSA-P256",
        "fail_closed_ocsp": True,
        "status": "active",
        "proposed_by": "sistema",
        "approved_by": "sistema-bootstrap",
        "activated_at": utc_now().isoformat(),
    }


@dataclass
class Case:
    id: str
    student: str
    career: str
    state: str = "SOLICITADO"
    reason: str = ""
    detained_stage: str | None = None
    uar_reviewer: str | None = None
    issued_at: str | None = None
    verification: dict | None = None
    documents: list = field(default_factory=list)
    appointment: str | None = None
    recipient: str | None = None
    delivery_certificate: dict | None = None
    history: list = field(default_factory=list)


class Store:
    """Adaptador sustituible por el repositorio PostgreSQL de Carlos."""

    def __init__(self):
        self.lock = RLock()
        self.cases: dict[str, Case] = {}
        self.slots: dict[str, dict] = {}
        self.closures: dict[tuple, str] = {}
        self.crypto_profiles: dict[str, dict] = {}
        self.audit_log: list[dict] = []
        self._seed_default_crypto_profile()

    def _seed_default_crypto_profile(self) -> None:
        profile = default_crypto_profile()
        self.crypto_profiles[profile["id"]] = profile

    def reset(self) -> None:
        with self.lock:
            self.cases.clear()
            self.slots.clear()
            self.closures.clear()
            self.crypto_profiles.clear()
            self.audit_log.clear()
            self._seed_default_crypto_profile()

    def active_profile(self) -> dict:
        for profile in self.crypto_profiles.values():
            if profile["status"] == "active":
                return profile
        raise RuntimeError("No existe un perfil criptográfico activo")

    def audit(self, actor: str, role: str, action: str, case_id: str | None = None, **details) -> dict:
        seq = len(self.audit_log) + 1
        prev_hash = self.audit_log[-1]["event_hash"] if self.audit_log else GENESIS_HASH
        body = {
            "seq": seq,
            "at": utc_now().isoformat(),
            "actor": actor,
            "role": role,
            "action": action,
            "case_id": case_id,
            "details": details,
            "prev_hash": prev_hash,
        }
        event_hash = sha256(f"{prev_hash}|{canonical_json(body)}".encode("utf-8")).hexdigest()
        entry = {**body, "event_hash": event_hash}
        self.audit_log.append(entry)
        return entry

    def verify_audit_chain(self) -> dict:
        expected_prev = GENESIS_HASH
        for entry in self.audit_log:
            body = {
                "seq": entry["seq"],
                "at": entry["at"],
                "actor": entry["actor"],
                "role": entry["role"],
                "action": entry["action"],
                "case_id": entry["case_id"],
                "details": entry["details"],
                "prev_hash": entry["prev_hash"],
            }
            recomputed = sha256(f"{expected_prev}|{canonical_json(body)}".encode("utf-8")).hexdigest()
            if entry["prev_hash"] != expected_prev or entry["event_hash"] != recomputed:
                return {
                    "valid": False,
                    "count": len(self.audit_log),
                    "broken_seq": entry["seq"],
                    "head_hash": self.audit_log[-1]["event_hash"],
                }
            expected_prev = entry["event_hash"]
        return {
            "valid": True,
            "count": len(self.audit_log),
            "broken_seq": None,
            "head_hash": expected_prev if self.audit_log else GENESIS_HASH,
        }

    def event(self, case: Case, actor: str, action: str, role: str = "sistema", **details) -> None:
        timestamp = utc_now().isoformat()
        case.history.append(dict(actor=actor, action=action, at=timestamp, **details))
        self.audit(actor=actor, role=role, action=action, case_id=case.id, **details)

    def document(self, content: bytes, kind: str, hash_algorithm: str = "SHA-256",
                 profile_id: str | None = None) -> dict:
        return {
            "id": uid(),
            "kind": kind,
            "sha256": sha256(content).hexdigest(),
            "hash_algorithm": hash_algorithm,
            "digest": compute_digest(content, hash_algorithm),
            "profile_id": profile_id,
        }


def demo_verify(document: dict, expected_hash: str, profile: dict | None = None,
                revocation_status: str = "good") -> dict:
    """Contrato enchufable de verificación. Stiven sustituye esto por PKI/OCSP real."""
    active = profile or default_crypto_profile()
    algo = document.get("hash_algorithm") or active["hash_algorithm"]
    actual_digest = document.get("digest") or document["sha256"]
    base = {
        "profile_id": active["id"],
        "hash_algorithm": algo,
        "signature_algorithm": active["signature_algorithm"],
        "digest": actual_digest,
        "revocation_status": revocation_status,
        "demo": True,
    }
    if not expected_hash or actual_digest != expected_hash:
        return {**base, "status": "FALLIDA", "detail": "Hash no coincide"}
    if revocation_status == "revoked":
        return {**base, "status": "FALLIDA", "detail": "Certificado revocado (OCSP/CRL)"}
    if revocation_status in ("unknown", "unavailable") and active.get("fail_closed_ocsp", True):
        return {
            **base,
            "status": "PENDIENTE_REVOCACION",
            "detail": "Revocación desconocida o servicio OCSP no disponible (fail-closed)",
        }
    return {
        **base,
        "status": "VALIDA",
        "detail": "Integridad verificada en modo demo (sustituir por firma y cadena CA de Stiven)",
    }
