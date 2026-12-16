#!/usr/bin/env python3
"""Aprovisiona los roles PostgreSQL del prototipo (C2).

Variables de entorno:
  DATABASE_ADMIN_URL       DSN de un rol dueño/superusuario (postgresql+psycopg://...)
  ESPE_APP_PASSWORD        contraseña para espe_app (obligatoria)
  ESPE_MIGRADOR_PASSWORD   contraseña para espe_migrador (opcional)

Ejemplo (DSN y contraseñas en variables de entorno, nunca en el repositorio):
  export DATABASE_ADMIN_URL='postgresql+psycopg://USUARIO@HOST:PUERTO/BASE'
  export ESPE_APP_PASSWORD="$ESPE_APP_PASSWORD"
  python scripts/db/roles.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.roles import provision_roles  # noqa: E402


def main() -> int:
    admin = os.getenv("DATABASE_ADMIN_URL")
    app_password = os.getenv("ESPE_APP_PASSWORD")
    migrador_password = os.getenv("ESPE_MIGRADOR_PASSWORD") or None
    if not admin or not app_password:
        print(
            "Faltan DATABASE_ADMIN_URL y/o ESPE_APP_PASSWORD en el entorno",
            file=sys.stderr,
        )
        return 2
    result = provision_roles(
        admin_dsn=admin,
        app_password=app_password,
        migrador_password=migrador_password,
    )
    print(
        f"Roles aprovisionados: app={result['app_role']}, "
        f"migrador={result['migrador_role'] or '(no solicitado)'}, "
        f"base={result['database']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
