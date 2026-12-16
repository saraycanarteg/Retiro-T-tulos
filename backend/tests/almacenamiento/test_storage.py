"""Pruebas de almacenamiento binario local y S3/MinIO (SigV4)."""
import os

import pytest

from app.modules.almacenamiento.storage import (
    LocalFileStorage,
    S3MinioStorage,
    StorageIntegrityError,
    StorageNotFoundError,
    build_storage_key,
)

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Title (Titulo Sintetico) >>\nendobj\n%%EOF\n"


def test_build_storage_key_sanitizes_and_rejects_traversal():
    key = build_storage_key("case-123", "resolucion", 1, "a" * 64, "application/pdf")
    assert key == f"expedientes/case-123/resolucion/v1-{'a' * 16}.pdf"
    with pytest.raises(ValueError):
        build_storage_key("../etc", "resolucion", 1, "a" * 64)
    with pytest.raises(ValueError):
        build_storage_key("case-123", "bad/kind", 1, "a" * 64)


def test_local_storage_roundtrip_and_tamper_detection(tmp_path):
    storage = LocalFileStorage(tmp_path)
    key = build_storage_key("exp-1", "resolucion", 1, "b" * 64, "application/pdf")
    stored = storage.put_bytes(key, PDF_BYTES, "application/pdf")
    assert storage.exists(key)
    assert storage.get_bytes(key, expected_sha256=stored.sha256) == PDF_BYTES

    # Alterar el archivo en disco dispara StorageIntegrityError.
    disk_file = tmp_path / key
    disk_file.write_bytes(PDF_BYTES + b"corrupto")
    with pytest.raises(StorageIntegrityError):
        storage.get_bytes(key, expected_sha256=stored.sha256)

    with pytest.raises(StorageNotFoundError):
        storage.get_bytes("expedientes/exp-1/resolucion/no-existe.pdf")


def test_minio_s3_sigv4_live_roundtrip_when_configured():
    endpoint = os.getenv("TEST_S3_ENDPOINT", "").strip()
    access_key = os.getenv("TEST_S3_ACCESS_KEY", "").strip()
    secret_key = os.getenv("TEST_S3_SECRET_KEY", "").strip()
    if not (endpoint and access_key and secret_key):
        pytest.skip(
            "Defina TEST_S3_ENDPOINT, TEST_S3_ACCESS_KEY y TEST_S3_SECRET_KEY "
            "para probar contra un servicio S3/MinIO real"
        )
    storage = S3MinioStorage(
        endpoint=endpoint,
        access_key=access_key,
        secret_key=secret_key,
        bucket=os.getenv("TEST_S3_BUCKET", "retiro-titulos-test"),
    )
    key = build_storage_key("exp-minio", "resolucion", 1, "c" * 64, "application/pdf")
    stored = storage.put_bytes(key, PDF_BYTES, "application/pdf")
    assert storage.exists(key)
    assert storage.get_bytes(key, expected_sha256=stored.sha256) == PDF_BYTES
    with pytest.raises(StorageIntegrityError):
        storage.get_bytes(key, expected_sha256="0" * 64)
