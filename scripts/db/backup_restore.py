#!/usr/bin/env python3
"""Respaldo cifrado, restauración y simulacro aislado (C4).

La frase de respaldo se lee de la variable de entorno ESPE_BACKUP_PASSPHRASE
(mínimo 12 caracteres); nunca se pasa por argumento de línea de comandos.

Ejemplos (preferir DSN en variables de entorno para no exponerlos en argv):
  export ESPE_BACKUP_PASSPHRASE='frase-larga-de-respaldo'
  export DATABASE_BACKUP_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test'
  python scripts/db/backup_restore.py backup --output backups/retiro.rtb
  python scripts/db/backup_restore.py drill

  export ESPE_RESTORE_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_restaurada'
  python scripts/db/backup_restore.py restore --backup backups/retiro.rtb
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy.engine import make_url  # noqa: E402

from app.db.backup import (  # noqa: E402
    decrypt_backup,
    dump_database,
    encrypt_backup,
    restore_database,
    run_restore_drill,
    BackupError,
)


def _passphrase() -> str:
    value = os.getenv("ESPE_BACKUP_PASSPHRASE", "")
    if not value:
        raise BackupError("Defina ESPE_BACKUP_PASSPHRASE en el entorno")
    return value


def _source_url(args) -> str:
    url = args.source_url or os.getenv("DATABASE_BACKUP_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise BackupError("Indique --source-url o defina DATABASE_BACKUP_URL/DATABASE_URL")
    return url


def cmd_backup(args) -> int:
    passphrase = _passphrase()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="retiro-backup-") as tmp:
        plain = Path(tmp) / "dump.pgcustom"
        dump_database(_source_url(args), plain, use_docker=args.docker or None)
        plaintext = plain.read_bytes()
    encrypted = encrypt_backup(plaintext, passphrase)
    output.write_bytes(encrypted)
    try:
        os.chmod(output, 0o600)
    except OSError:
        pass
    from hashlib import sha256

    print(
        json.dumps(
            {
                "ok": True,
                "file": str(output),
                "format": "RTB1/v1 (AES-256-GCM, clave Scrypt con parámetros versionados)",
                "plaintext_bytes": len(plaintext),
                "encrypted_bytes": len(encrypted),
                "ciphertext_sha256": sha256(encrypted).hexdigest(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _target_url(args) -> str:
    url = args.target_url or os.getenv("ESPE_RESTORE_URL") or os.getenv("DATABASE_RESTORE_URL")
    if not url:
        raise BackupError(
            "Indique --target-url o defina ESPE_RESTORE_URL/DATABASE_RESTORE_URL"
        )
    return url


def cmd_restore(args) -> int:
    passphrase = _passphrase()
    target_url = _target_url(args)
    blob = Path(args.backup).read_bytes()
    plaintext = decrypt_backup(blob, passphrase)
    with tempfile.TemporaryDirectory(prefix="retiro-restore-") as tmp:
        dump = Path(tmp) / "restore.pgcustom"
        dump.write_bytes(plaintext)
        restore_database(target_url, dump, use_docker=args.docker or None)
    redacted = make_url(target_url).render_as_string(hide_password=True)
    print(json.dumps({"ok": True, "restored_to": redacted}, indent=2))
    return 0


def cmd_drill(args) -> int:
    result = run_restore_drill(
        _source_url(args),
        _passphrase(),
        target_db_name=args.target_db,
        admin_url=args.admin_url,
        use_docker=args.docker or None,
        keep_artifacts=args.keep_artifacts,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result["ok"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="Respalda y cifra la base")
    p_backup.add_argument("--source-url", "--database-url", dest="source_url", default=None)
    p_backup.add_argument("--output", required=True)
    p_backup.add_argument("--docker", action="store_true", help="Forzar pg_dump vía Docker")
    p_backup.set_defaults(func=cmd_backup)

    p_restore = sub.add_parser("restore", help="Descifra y restaura en una base existente")
    p_restore.add_argument("--backup", required=True)
    p_restore.add_argument(
        "--target-url",
        default=None,
        help="DSN destino; preferible usar ESPE_RESTORE_URL para no exponerlo en argv",
    )
    p_restore.add_argument("--docker", action="store_true", help="Forzar pg_restore vía Docker")
    p_restore.set_defaults(func=cmd_restore)

    p_drill = sub.add_parser("drill", help="Simulacro: respaldo → restauración aislada → comparación")
    p_drill.add_argument("--source-url", default=None)
    p_drill.add_argument("--admin-url", default=None)
    p_drill.add_argument("--target-db", default="retiro_restore_drill")
    p_drill.add_argument("--docker", action="store_true")
    p_drill.add_argument("--keep-artifacts", action="store_true")
    p_drill.set_defaults(func=cmd_drill)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except BackupError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
