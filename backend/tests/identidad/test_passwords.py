"""Pruebas unitarias de Argon2id (CR-06)."""
import pytest

from app.modules.identidad.passwords import (
    hash_password,
    needs_rehash,
    verify_password,
)


def test_hash_es_argon2id_e_incluye_sal_propia():
    h1 = hash_password("contraseña-de-prueba")
    h2 = hash_password("contraseña-de-prueba")
    assert h1.startswith("$argon2id$")
    assert h2.startswith("$argon2id$")
    assert h1 != h2  # sal aleatoria por hash
    assert "contraseña-de-prueba" not in h1


def test_verify_solo_acepta_la_contrasena_correcta():
    h = hash_password("contraseña-de-prueba")
    assert verify_password(h, "contraseña-de-prueba") is True
    assert verify_password(h, "otra-contraseña") is False
    assert verify_password(h, "") is False
    assert verify_password("no-es-un-hash", "contraseña-de-prueba") is False
    assert verify_password("$argon2id$roto", "contraseña-de-prueba") is False


def test_politica_minima_y_rehash():
    with pytest.raises(ValueError):
        hash_password("corta")
    with pytest.raises(ValueError):
        hash_password(12345678)  # type: ignore[arg-type]
    h = hash_password("contraseña-de-prueba")
    assert needs_rehash(h) is False
    assert needs_rehash("no-es-un-hash") is True
