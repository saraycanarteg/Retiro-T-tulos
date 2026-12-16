from hashlib import sha256

import pytest

from app.modules.criptografia.verificacion import (
    ALLOWED_PROFILES,
    verify_document,
    verify_hash,
)


def test_hash_original_vs_alterado_es_determinista():
    original = b"resolucion ficticia"
    digest = sha256(original).hexdigest()

    valido = verify_hash(original, digest)
    alterado = verify_hash(original + b"!", digest)

    assert valido.status == "VALIDA"
    assert alterado.status == "FALLIDA"
    assert alterado.sha256 != digest


def test_firma_emisor_y_certificado_invalidos_no_son_validos():
    content = b"documento firmado de prueba"
    digest = sha256(content).hexdigest()

    firma = verify_document(
        content,
        digest,
        profile="demo-pades-v1",
        signature_status="FALLIDA",
        issuer="SENESCYT_TEST",
        certificate_status="VALIDA",
    )
    emisor = verify_document(
        content,
        digest,
        profile="demo-pades-v1",
        signature_status="VALIDA",
        issuer="EMISOR_DESCONOCIDO",
        certificate_status="VALIDA",
    )
    certificado = verify_document(
        content,
        digest,
        profile="demo-pades-v1",
        signature_status="VALIDA",
        issuer="SENESCYT_TEST",
        certificate_status="REVOCADO",
    )

    assert firma.status == "FALLIDA"
    assert emisor.status == "PENDIENTE"
    assert certificado.status == "FALLIDA"


def test_perfil_permitido_y_desconocido():
    content = b"perfil"
    digest = sha256(content).hexdigest()

    assert "sha256-v1" in ALLOWED_PROFILES
    assert verify_document(content, digest, profile="sha256-v1").status == "VALIDA"
    with pytest.raises(ValueError, match="desconocido"):
        verify_document(content, digest, profile="algoritmo-obsoleto")
