"""Almacenamiento binario de documentos con soporte local y MinIO/S3 (SigV4).

Usa claves deterministas libres de path traversal y valida SHA-256 en lectura
para detectar alteración silenciosa en el almacenamiento.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlparse

import httpx

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_MEDIA_EXTENSIONS = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/json": "json",
}


class StorageError(RuntimeError):
    """Error genérico al leer o escribir en el almacenamiento de objetos."""


class StorageNotFoundError(StorageError):
    """El objeto referenciado por storage_key no existe."""


class StorageIntegrityError(StorageError):
    """El SHA-256 leído no coincide con el digest esperado."""


@dataclass(frozen=True)
class StoredObject:
    storage_key: str
    sha256: str
    size_bytes: int
    media_type: str


class DocumentStorage(Protocol):
    def put_bytes(self, key: str, data: bytes, media_type: str) -> StoredObject: ...

    def get_bytes(self, key: str, expected_sha256: str | None = None) -> bytes: ...

    def exists(self, key: str) -> bool: ...


def _sanitize_segment(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or not _SAFE_SEGMENT.match(cleaned) or cleaned in (".", ".."):
        raise ValueError(f"Segmento de clave inválido ({label}): {value!r}")
    return cleaned


def build_storage_key(
    case_id: str,
    kind: str,
    version: int,
    sha256_hex: str,
    media_type: str = "application/pdf",
) -> str:
    if version < 1:
        raise ValueError("version debe ser >= 1")
    safe_case = _sanitize_segment(case_id, "case_id")
    safe_kind = _sanitize_segment(kind, "kind")
    safe_hash = _sanitize_segment(sha256_hex.lower(), "sha256")
    ext = _MEDIA_EXTENSIONS.get(media_type, "bin")
    return f"expedientes/{safe_case}/{safe_kind}/v{version}-{safe_hash[:16]}.{ext}"


def _verify_digest(data: bytes, expected_sha256: str | None) -> None:
    if expected_sha256 is None:
        return
    actual = hashlib.sha256(data).hexdigest()
    if not hmac.compare_digest(actual, expected_sha256.lower()):
        raise StorageIntegrityError(
            f"Integridad comprometida: esperado {expected_sha256[:12]}..., leído {actual[:12]}..."
        )


class LocalFileStorage:
    """Almacenamiento binario local en disco para desarrollo y pruebas sin MinIO."""

    def __init__(self, root_dir: str | Path):
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        parts = key.split("/")
        for part in parts:
            _sanitize_segment(part, "key")
        target = (self.root.joinpath(*parts)).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("La clave escapa del directorio raíz") from exc
        return target

    def put_bytes(self, key: str, data: bytes, media_type: str) -> StoredObject:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()
        tmp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            tmp_path.write_bytes(data)
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        return StoredObject(
            storage_key=key,
            sha256=digest,
            size_bytes=len(data),
            media_type=media_type,
        )

    def get_bytes(self, key: str, expected_sha256: str | None = None) -> bytes:
        target = self._resolve(key)
        if not target.is_file():
            raise StorageNotFoundError(f"Objeto no encontrado: {key}")
        data = target.read_bytes()
        _verify_digest(data, expected_sha256)
        return data

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _hmac_sha256(f"AWS4{secret_key}".encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


class S3MinioStorage:
    """Cliente S3/MinIO path-style con firma AWS4-HMAC-SHA256 y payload firmado."""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        *,
        region: str = "us-east-1",
        timeout: float = 10.0,
    ):
        if not endpoint or not access_key or not secret_key or not bucket:
            raise ValueError("endpoint, access_key, secret_key y bucket son obligatorios")
        parsed = urlparse(endpoint.rstrip("/"))
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Endpoint S3 inválido: {endpoint!r}")
        self.endpoint = endpoint.rstrip("/")
        self.host = parsed.netloc
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = _sanitize_segment(bucket, "bucket")
        self.region = region
        self.timeout = timeout
        self._bucket_ready = False

    def _signed_headers(
        self,
        method: str,
        canonical_uri: str,
        payload_hash: str,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")

        headers: dict[str, str] = {
            "host": self.host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if extra_headers:
            for name, value in extra_headers.items():
                headers[name.lower()] = value.strip()

        sorted_names = sorted(headers)
        canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted_names)
        signed_headers = ";".join(sorted_names)
        canonical_request = "\n".join(
            [
                method.upper(),
                canonical_uri,
                "",
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            _signing_key(self.secret_key, date_stamp, self.region),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        authorization = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        result = {k: v for k, v in headers.items() if k != "host"}
        result["Authorization"] = authorization
        return result

    def _object_uri(self, key: str) -> str:
        parts = [_sanitize_segment(p, "key") for p in key.split("/")]
        encoded = "/".join(quote(p, safe="-_.~") for p in parts)
        return f"/{self.bucket}/{encoded}"

    def ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        uri = f"/{self.bucket}"
        with httpx.Client(timeout=self.timeout) as client:
            head = client.head(
                f"{self.endpoint}{uri}",
                headers=self._signed_headers("HEAD", uri, EMPTY_SHA256),
            )
            if head.status_code == 200:
                self._bucket_ready = True
                return
            if head.status_code != 404:
                raise StorageError(f"Error consultando bucket S3 ({head.status_code})")
            created = client.put(
                f"{self.endpoint}{uri}",
                headers=self._signed_headers("PUT", uri, EMPTY_SHA256),
            )
            if created.status_code not in (200, 204, 409):
                raise StorageError(
                    f"No se pudo crear el bucket privado ({created.status_code}): {created.text}"
                )
            self._bucket_ready = True

    def put_bytes(self, key: str, data: bytes, media_type: str) -> StoredObject:
        self.ensure_bucket()
        digest = hashlib.sha256(data).hexdigest()
        uri = self._object_uri(key)
        headers = self._signed_headers(
            "PUT", uri, digest, extra_headers={"content-type": media_type}
        )
        with httpx.Client(timeout=self.timeout) as client:
            response = client.put(f"{self.endpoint}{uri}", content=data, headers=headers)
        if response.status_code not in (200, 201):
            raise StorageError(
                f"Error subiendo objeto a MinIO/S3 ({response.status_code}): {response.text}"
            )
        return StoredObject(
            storage_key=key,
            sha256=digest,
            size_bytes=len(data),
            media_type=media_type,
        )

    def get_bytes(self, key: str, expected_sha256: str | None = None) -> bytes:
        uri = self._object_uri(key)
        headers = self._signed_headers("GET", uri, EMPTY_SHA256)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.get(f"{self.endpoint}{uri}", headers=headers)
        if response.status_code == 404:
            raise StorageNotFoundError(f"Objeto no encontrado en MinIO/S3: {key}")
        if response.status_code != 200:
            raise StorageError(
                f"Error descargando objeto desde MinIO/S3 ({response.status_code})"
            )
        data = response.content
        _verify_digest(data, expected_sha256)
        return data

    def exists(self, key: str) -> bool:
        uri = self._object_uri(key)
        headers = self._signed_headers("HEAD", uri, EMPTY_SHA256)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.head(f"{self.endpoint}{uri}", headers=headers)
        return response.status_code == 200


def build_storage_from_env() -> DocumentStorage:
    endpoint = os.getenv("ESPE_S3_ENDPOINT", "").strip()
    if endpoint:
        return S3MinioStorage(
            endpoint=endpoint,
            access_key=os.getenv("ESPE_S3_ACCESS_KEY", "").strip(),
            secret_key=os.getenv("ESPE_S3_SECRET_KEY", "").strip(),
            bucket=os.getenv("ESPE_S3_BUCKET", "retiro-titulos-privado").strip(),
            region=os.getenv("ESPE_S3_REGION", "us-east-1").strip() or "us-east-1",
        )
    configured_dir = os.getenv("ESPE_STORAGE_DIR", "").strip()
    if configured_dir:
        return LocalFileStorage(configured_dir)
    return LocalFileStorage(Path(tempfile.gettempdir()) / "retiro-titulos-storage")
