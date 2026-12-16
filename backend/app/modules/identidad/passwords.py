"""Hash y verificación de contraseñas con Argon2id (CR-06).

No se usa todavía en endpoints HTTP; C6 conecta login/sesiones y reemplaza las
cabeceras demo. Los hashes nunca se registran en bitácora ni logs.
"""
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 8

_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    """Devuelve un hash Argon2id; exige una longitud mínima razonable."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres"
        )
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True solo si la contraseña coincide; hashes inválidos no autentican."""
    if not isinstance(password, str) or not password:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Indica si el hash debe actualizarse a los parámetros actuales."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, VerificationError, ValueError):
        return True
