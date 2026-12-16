#!/usr/bin/env python3
"""Crea usuarios sintéticos de demostración para el modo PostgreSQL (C6).

Variables:
  DATABASE_ADMIN_URL       DSN dueño/superusuario (o DATABASE_MIGRATION_URL)
  ESPE_DEMO_PASSWORD       contraseña de demostración (mínimo 8 caracteres)

Usuarios creados (idempotente): estudiante1, estudiante2, director1, uar1, senescyt1.
No usar contraseñas reales ni datos personales reales.
"""
import json
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.roles import to_psycopg_dsn  # noqa: E402
from app.modules.identidad.passwords import hash_password  # noqa: E402

DEMO_USERS = (
    ("estudiante1", "estudiante"),
    ("estudiante2", "estudiante"),
    ("director1", "director"),
    ("uar1", "uar"),
    ("uar2", "uar"),
    ("senescyt1", "senescyt"),
)


def main() -> int:
    admin = os.getenv("DATABASE_ADMIN_URL") or os.getenv("DATABASE_MIGRATION_URL")
    password = os.getenv("ESPE_DEMO_PASSWORD", "")
    if not admin or not password:
        print(
            "Defina DATABASE_ADMIN_URL (o DATABASE_MIGRATION_URL) y ESPE_DEMO_PASSWORD",
            file=sys.stderr,
        )
        return 2
    if len(password) < 8:
        print("ESPE_DEMO_PASSWORD debe tener al menos 8 caracteres", file=sys.stderr)
        return 2
    password_hash = hash_password(password)
    created = []
    with psycopg.connect(to_psycopg_dsn(admin), autocommit=True) as conn:
        for username, role in DEMO_USERS:
            uid = conn.execute(
                """
                INSERT INTO identidad.usuarios
                    (usuario, nombre_visible, password_hash, activo)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (usuario) DO UPDATE
                SET password_hash = EXCLUDED.password_hash, activo = true
                RETURNING id
                """,
                (username, username, password_hash),
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO identidad.roles_asignados (usuario_id, rol)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
                """,
                (uid, role),
            )
            created.append({"id": str(uid), "usuario": username, "rol": role})
    print(json.dumps({"ok": True, "usuarios": created}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
