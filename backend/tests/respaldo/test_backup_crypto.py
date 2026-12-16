"""Pruebas unitarias de cifrado autenticado y comparación de snapshots (C4)."""
import pytest

from app.db.backup import (
    BACKUP_MAGIC,
    BackupAuthenticationError,
    BackupError,
    compare_snapshots,
    decrypt_backup,
    encrypt_backup,
)

PASS = "frase-de-respaldo-segura-2026"


def test_cifrado_autenticado_ida_y_vuelta():
    plaintext = b"PGDMP-ficticio\x00\x01datos sinteticos" * 10
    blob = encrypt_backup(plaintext, PASS)
    assert blob.startswith(BACKUP_MAGIC)
    assert plaintext[:16] not in blob
    assert decrypt_backup(blob, PASS) == plaintext


def test_frase_incorrecta_o_archivo_alterado_falla_cerrado():
    blob = encrypt_backup(b"contenido del respaldo", PASS)
    with pytest.raises(BackupAuthenticationError):
        decrypt_backup(blob, "frase-incorrecta-2026")
    # Alterar un byte del ciphertext (incluye el tag GCM).
    tampered = bytearray(blob)
    tampered[-1] ^= 0x01
    with pytest.raises(BackupAuthenticationError):
        decrypt_backup(bytes(tampered), PASS)
    # Alterar el header (salt/nonce) también debe fallar por AAD.
    header_tampered = bytearray(blob)
    header_tampered[len(BACKUP_MAGIC)] ^= 0x01
    with pytest.raises(BackupAuthenticationError):
        decrypt_backup(bytes(header_tampered), PASS)
    with pytest.raises(BackupAuthenticationError):
        decrypt_backup(b"NOES" + blob, PASS)
    with pytest.raises(BackupAuthenticationError):
        decrypt_backup(blob[:20], PASS)


def test_frase_corta_y_dos_cifrados_difieren():
    with pytest.raises(BackupError):
        encrypt_backup(b"x", "corta")
    a = encrypt_backup(b"mismo texto", PASS)
    b = encrypt_backup(b"mismo texto", PASS)
    assert a != b  # sal y nonce aleatorios
    assert decrypt_backup(a, PASS) == decrypt_backup(b, PASS)


def test_compare_snapshots_detecta_diferencias_por_tabla():
    source = {
        "tables": {
            "identidad.usuarios": {"rows": 2, "sha256": "aa"},
            "agenda.cupos": {"rows": 1, "sha256": "bb"},
        }
    }
    restored = {
        "tables": {
            "identidad.usuarios": {"rows": 2, "sha256": "aa"},
            "agenda.cupos": {"rows": 1, "sha256": "bb"},
        }
    }
    assert compare_snapshots(source, restored)["equal"] is True

    restored["tables"]["agenda.cupos"] = {"rows": 1, "sha256": "cc"}
    restored["tables"]["auditoria.eventos"] = {"rows": 0, "sha256": "dd"}
    result = compare_snapshots(source, restored)
    assert result["equal"] is False
    issues = {d["table"]: d["issue"] for d in result["differences"]}
    assert issues["agenda.cupos"] == "contenido distinto"
    assert issues["auditoria.eventos"] == "falta en origen"
