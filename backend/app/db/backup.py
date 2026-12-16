"""Respaldos cifrados y simulacro de restauración aislada (tarea C4).

Formato de archivo `.rtb` (RTB1):
    magic(4) || salt(16) || nonce(12) || AES-256-GCM(ciphertext || tag)
La clave se deriva de la frase de respaldo con Scrypt. El header completo se usa
como AAD, por lo que alterar magic/salt/nonce también invalida la autenticación.

El volcado usa `pg_dump --format=custom --no-owner --no-privileges`; la
restauración usa `pg_restore --no-owner --no-privileges --exit-on-error` en una
base aislada. Si no hay binarios locales de PostgreSQL, se usa Docker con la
imagen `postgres:16-alpine` y `--network host` para bases locales.
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from psycopg import sql
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .roles import to_psycopg_dsn

BACKUP_MAGIC = b"RTB1"
FORMAT_VERSION = 1
KDF_ID_SCRYPT = 1
SALT_BYTES = 16
NONCE_BYTES = 12
KEY_BYTES = 32
MIN_PASSPHRASE_LENGTH = 12
SCRYPT_LOG2_N = 17
SCRYPT_N = 1 << SCRYPT_LOG2_N
SCRYPT_R = 8
SCRYPT_P = 1
PARAMS_BYTES = 5  # version, kdf_id, log2_n, r, p
SCHEMAS = ("identidad", "expedientes", "agenda", "auditoria")
_DB_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


class BackupError(RuntimeError):
    """Error de respaldo/restauración."""


class BackupAuthenticationError(BackupError):
    """Frase incorrecta, archivo alterado o formato inválido."""


def _derive_key(
    passphrase: str,
    salt: bytes,
    *,
    log2_n: int = SCRYPT_LOG2_N,
    r: int = SCRYPT_R,
    p: int = SCRYPT_P,
) -> bytes:
    return Scrypt(salt=salt, length=KEY_BYTES, n=1 << log2_n, r=r, p=p).derive(
        passphrase.encode("utf-8")
    )


def encrypt_backup(plaintext: bytes, passphrase: str) -> bytes:
    """Cifra un dump binario con AES-256-GCM y clave derivada por Scrypt.

    Header versionado (AAD completo): magic(4) || version(1) || kdf_id(1) ||
    log2_n(1) || r(1) || p(1) || salt(16) || nonce(12) || ciphertext||tag.
    """
    if not isinstance(passphrase, str) or len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise BackupError(
            f"La frase de respaldo debe tener al menos {MIN_PASSPHRASE_LENGTH} caracteres"
        )
    salt = secrets.token_bytes(SALT_BYTES)
    nonce = secrets.token_bytes(NONCE_BYTES)
    params = bytes(
        [FORMAT_VERSION, KDF_ID_SCRYPT, SCRYPT_LOG2_N, SCRYPT_R, SCRYPT_P]
    )
    header = BACKUP_MAGIC + params + salt + nonce
    key = _derive_key(passphrase, salt)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, header)
    return header + ciphertext


def decrypt_backup(blob: bytes, passphrase: str) -> bytes:
    """Descifra y autentica un archivo .rtb; falla cerrado ante cualquier altering."""
    minimum = len(BACKUP_MAGIC) + PARAMS_BYTES + SALT_BYTES + NONCE_BYTES + 16
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < minimum:
        raise BackupAuthenticationError("Archivo de respaldo inválido o truncado")
    blob = bytes(blob)
    if blob[: len(BACKUP_MAGIC)] != BACKUP_MAGIC:
        raise BackupAuthenticationError("Formato de respaldo desconocido")
    offset = len(BACKUP_MAGIC)
    version, kdf_id, log2_n, r, p = blob[offset : offset + PARAMS_BYTES]
    if version != FORMAT_VERSION or kdf_id != KDF_ID_SCRYPT:
        raise BackupAuthenticationError("Versión o KDF de respaldo no soportados")
    if not (10 <= log2_n <= 22 and 1 <= r <= 32 and 1 <= p <= 16):
        raise BackupAuthenticationError("Parámetros KDF de respaldo inválidos")
    salt_start = offset + PARAMS_BYTES
    nonce_start = salt_start + SALT_BYTES
    ct_start = nonce_start + NONCE_BYTES
    salt = blob[salt_start:nonce_start]
    nonce = blob[nonce_start:ct_start]
    header = blob[:ct_start]
    try:
        key = _derive_key(str(passphrase), salt, log2_n=log2_n, r=r, p=p)
        return AESGCM(key).decrypt(nonce, blob[ct_start:], header)
    except InvalidTag as exc:
        raise BackupAuthenticationError(
            "No se pudo autenticar el respaldo (frase incorrecta o archivo alterado)"
        ) from exc
    except Exception as exc:
        raise BackupAuthenticationError(f"Respaldo inválido: {exc}") from exc


def _normalize(value: Any) -> Any:
    if isinstance(value, datetime):
        return (
            value.astimezone(timezone.utc).isoformat()
            if value.tzinfo is not None
            else value.isoformat()
        )
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    return value


def _qident(name: str) -> str:
    if not _IDENT_RE.fullmatch(name):
        raise BackupError(f"Identificador SQL inesperado: {name!r}")
    return f'"{name}"'


def snapshot_database(engine) -> dict[str, Any]:
    """Huella determinista por tabla (filas ordenadas por PK) para comparar."""
    inspector = inspect(engine)
    specs: list[tuple[str, str]] = []
    for schema in SCHEMAS:
        for table in sorted(inspector.get_table_names(schema=schema)):
            specs.append((schema, table))
    if "alembic_version" in inspector.get_table_names(schema="public"):
        specs.append(("public", "alembic_version"))

    tables: dict[str, dict[str, Any]] = {}
    total_rows = 0
    with engine.connect() as conn:
        for schema, table in specs:
            pk = inspector.get_pk_constraint(table, schema=schema).get(
                "constrained_columns"
            ) or []
            columns = [c["name"] for c in inspector.get_columns(table, schema=schema)]
            order_cols = pk or columns
            order_sql = ", ".join(_qident(c) for c in order_cols)
            rows = conn.execute(
                text(
                    f"SELECT * FROM {_qident(schema)}.{_qident(table)} "
                    f"ORDER BY {order_sql}"
                )
            ).mappings().all()
            normalized = [
                {key: _normalize(row[key]) for key in row.keys()} for row in rows
            ]
            canonical = json.dumps(
                normalized,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                default=str,
            )
            tables[f"{schema}.{table}"] = {
                "rows": len(normalized),
                "sha256": sha256(canonical.encode("utf-8")).hexdigest(),
            }
            total_rows += len(normalized)
    return {"tables": tables, "table_count": len(tables), "total_rows": total_rows}


def compare_snapshots(source: dict[str, Any], restored: dict[str, Any]) -> dict[str, Any]:
    """Compara dos snapshots y devuelve diferencias legibles por tabla."""
    differences: list[dict[str, Any]] = []
    names = sorted(set(source["tables"]) | set(restored["tables"]))
    for name in names:
        left = source["tables"].get(name)
        right = restored["tables"].get(name)
        if left is None:
            differences.append({"table": name, "issue": "falta en origen", "restored": right})
        elif right is None:
            differences.append({"table": name, "issue": "falta en restaurada", "source": left})
        elif left != right:
            differences.append(
                {"table": name, "issue": "contenido distinto", "source": left, "restored": right}
            )
    return {
        "equal": not differences,
        "tables_compared": len(names),
        "differences": differences,
    }


def _validate_db_name(dbname: str) -> None:
    if not _DB_NAME_RE.fullmatch(dbname):
        raise BackupError(
            "Nombre de base inválido (use minúsculas, números y guion bajo; máx. 63)"
        )


def create_database(admin_url: str, dbname: str, *, drop_if_exists: bool = True) -> None:
    _validate_db_name(dbname)
    with psycopg.connect(to_psycopg_dsn(admin_url), autocommit=True) as conn:
        if drop_if_exists:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(dbname)
                )
            )
        conn.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                sql.Identifier(dbname)
            )
        )


def drop_database(admin_url: str, dbname: str) -> None:
    _validate_db_name(dbname)
    with psycopg.connect(to_psycopg_dsn(admin_url), autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(dbname)
            )
        )


def database_url_for(admin_url: str, dbname: str) -> str:
    _validate_db_name(dbname)
    return make_url(admin_url).set(database=dbname).render_as_string(hide_password=False)


def _pg_parts(database_url: str) -> dict[str, Any]:
    url = make_url(database_url)
    return {
        "host": url.host or "127.0.0.1",
        "port": int(url.port or 5432),
        "user": url.username or "",
        "password": url.password or "",
        "database": url.database or "",
    }


def _pg_binary(tool: str, pg_bin: str | None = None) -> str | None:
    candidates: list[Path] = []
    if pg_bin:
        p = Path(pg_bin)
        if p.is_dir():
            candidates.append(p / tool)
        elif p.name == tool:
            candidates.append(p)
    found = shutil.which(tool)
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.exists() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _run(cmd: list[str], *, env: dict[str, str] | None = None, timeout: int = 180) -> None:
    try:
        proc = subprocess.run(
            cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupError(f"Tiempo agotado ejecutando {' '.join(cmd[:3])}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-2000:]
        raise BackupError(
            f"Herramienta PostgreSQL falló ({proc.returncode}): {detail}"
        )


def _is_local_host(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def _local_conn_dsn(database_url: str) -> str:
    # Sin contraseña en el argumento; se pasa por PGPASSWORD.
    return (
        make_url(database_url)
        .set(drivername="postgresql")
        .set(password=None)
        .render_as_string(hide_password=False)
    )


def _minimal_env(password: str) -> dict[str, str]:
    """Entorno mínimo para subprocesos: nunca hereda ESPE_BACKUP_PASSPHRASE."""
    env = {"PGPASSWORD": password, "PATH": os.environ.get("PATH", "")}
    for key in ("HOME", "LANG", "LC_ALL", "TMPDIR", "DOCKER_CONFIG", "XDG_RUNTIME_DIR"):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def _docker_base(parts: dict[str, Any], image: str) -> tuple[list[str], str, dict[str, str]]:
    if shutil.which("docker") is None:
        raise BackupError(
            "No se encontró pg_dump/pg_restore local ni Docker para respaldar/restaurar"
        )
    env = _minimal_env(parts["password"])
    if _is_local_host(parts["host"]):
        network = ["--network", "host"]
        host = "127.0.0.1"
    else:
        network = []
        host = parts["host"]
    return (
        ["docker", "run", "--rm", *network, "-e", "PGPASSWORD"],
        host,
        env,
    )


def _resolve_use_docker(use_docker: bool | None) -> bool:
    if use_docker is not None:
        return use_docker
    return os.getenv("ESPE_BACKUP_USE_DOCKER", "0") == "1"


def dump_database(
    database_url: str,
    output_file: str | Path,
    *,
    pg_bin: str | None = None,
    use_docker: bool | None = None,
    docker_image: str = "postgres:16-alpine",
) -> Path:
    output_file = Path(output_file)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    use_docker = _resolve_use_docker(use_docker)
    binary = None if use_docker else _pg_binary("pg_dump", pg_bin)
    parts = _pg_parts(database_url)

    if binary is not None:
        env = _minimal_env(parts["password"])
        _run(
            [
                binary,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(output_file),
                _local_conn_dsn(database_url),
            ],
            env=env,
        )
        return output_file

    if use_docker is False:
        raise BackupError("No se encontró el binario pg_dump solicitado")
    base, host, env = _docker_base(parts, docker_image)
    if not parts["user"] or not parts["database"]:
        raise BackupError("URL de base incompleta para pg_dump")
    _run(
        [
            *base,
            "-v",
            f"{output_file.parent.resolve()}:/backup",
            docker_image,
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--file",
            f"/backup/{output_file.name}",
            "-h",
            host,
            "-p",
            str(parts["port"]),
            "-U",
            parts["user"],
            "-d",
            parts["database"],
        ],
        env=env,
    )
    return output_file


def restore_database(
    target_url: str,
    dump_file: str | Path,
    *,
    pg_bin: str | None = None,
    use_docker: bool | None = None,
    docker_image: str = "postgres:16-alpine",
) -> None:
    dump_file = Path(dump_file)
    if not dump_file.is_file():
        raise BackupError(f"Archivo de volcado inexistente: {dump_file}")
    use_docker = _resolve_use_docker(use_docker)
    binary = None if use_docker else _pg_binary("pg_restore", pg_bin)
    parts = _pg_parts(target_url)

    if binary is not None:
        env = _minimal_env(parts["password"])
        _run(
            [
                binary,
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                "--dbname",
                _local_conn_dsn(target_url),
                str(dump_file),
            ],
            env=env,
        )
        return

    if use_docker is False:
        raise BackupError("No se encontró el binario pg_restore solicitado")
    base, host, env = _docker_base(parts, docker_image)
    if not parts["user"] or not parts["database"]:
        raise BackupError("URL de base incompleta para pg_restore")
    _run(
        [
            *base,
            "-v",
            f"{dump_file.parent.resolve()}:/backup:ro",
            docker_image,
            "pg_restore",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "-h",
            host,
            "-p",
            str(parts["port"]),
            "-U",
            parts["user"],
            "-d",
            parts["database"],
            f"/backup/{dump_file.name}",
        ],
        env=env,
    )


def run_restore_drill(
    source_url: str,
    passphrase: str,
    *,
    target_db_name: str = "retiro_restore_drill",
    admin_url: str | None = None,
    pg_bin: str | None = None,
    use_docker: bool | None = None,
    docker_image: str = "postgres:16-alpine",
    workdir: str | Path | None = None,
    keep_artifacts: bool = False,
    cleanup_target: bool = True,
) -> dict[str, Any]:
    """Simulacro completo: respaldo cifrado → restauración aislada → comparación."""
    _validate_db_name(target_db_name)
    admin = admin_url or source_url
    tmpdir: Path | None = Path(
        tempfile.mkdtemp(prefix="retiro-c4-", dir=str(workdir) if workdir else None)
    )
    target_created = False
    target_engine = None
    try:
        source_engine = create_engine(source_url, future=True)
        source_snapshot = snapshot_database(source_engine)
        source_engine.dispose()

        plain_dump = tmpdir / "source.dump"
        dump_database(
            source_url,
            plain_dump,
            pg_bin=pg_bin,
            use_docker=use_docker,
            docker_image=docker_image,
        )
        plain_bytes = plain_dump.read_bytes()
        plain_dump.unlink(missing_ok=True)
        plaintext_hash = sha256(plain_bytes).hexdigest()

        encrypted = encrypt_backup(plain_bytes, passphrase)
        backup_file = tmpdir / "source.dump.rtb"
        backup_file.write_bytes(encrypted)
        try:
            os.chmod(backup_file, 0o600)
        except OSError:
            pass

        decrypted = decrypt_backup(backup_file.read_bytes(), passphrase)
        restored_dump = tmpdir / "restore.dump"
        restored_dump.write_bytes(decrypted)
        try:
            os.chmod(restored_dump, 0o600)
        except OSError:
            pass

        create_database(admin, target_db_name, drop_if_exists=True)
        target_created = True
        target_url = database_url_for(admin, target_db_name)
        try:
            restore_database(
                target_url,
                restored_dump,
                pg_bin=pg_bin,
                use_docker=use_docker,
                docker_image=docker_image,
            )
        finally:
            restored_dump.unlink(missing_ok=True)

        target_engine = create_engine(target_url, future=True)
        restored_snapshot = snapshot_database(target_engine)
        comparison = compare_snapshots(source_snapshot, restored_snapshot)
        from app.modules.auditoria.service import verify_audit_chain

        with Session(target_engine) as session:
            audit = verify_audit_chain(session).as_dict()
        target_engine.dispose()
        target_engine = None

        result: dict[str, Any] = {
            "ok": bool(comparison["equal"] and audit["valid"]),
            "backup": {
                "format": "RTB1/v1 (AES-256-GCM, clave Scrypt con parámetros versionados)",
                "encrypted_bytes": len(encrypted),
                "ciphertext_sha256": sha256(encrypted).hexdigest(),
                "plaintext_sha256": plaintext_hash,
            },
            "comparison": comparison,
            "audit_chain": audit,
            "source": {
                "table_count": source_snapshot["table_count"],
                "total_rows": source_snapshot["total_rows"],
            },
            "target_db": target_db_name,
        }
        if keep_artifacts:
            result["artifacts_dir"] = str(tmpdir)
            result["backup_file"] = str(backup_file)
            tmpdir = None
        return result
    finally:
        cleanup_errors: list[str] = []
        if target_engine is not None:
            target_engine.dispose()
        if target_created and cleanup_target:
            try:
                drop_database(admin, target_db_name)
            except Exception as exc:
                cleanup_errors.append(f"no se pudo eliminar la base {target_db_name}: {exc}")
        if tmpdir is not None:
            try:
                shutil.rmtree(tmpdir)
            except Exception as exc:
                cleanup_errors.append(f"no se pudo eliminar el temporal {tmpdir}: {exc}")
        if cleanup_errors and sys.exc_info()[0] is None:
            raise BackupError("Limpieza incompleta del simulacro: " + "; ".join(cleanup_errors))
