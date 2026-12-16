#!/usr/bin/env python3
"""Verifica que espe_app no pueda hacer DDL ni mutar auditoria.eventos (C2).

Variable de entorno:
  ESPE_APP_URL   DSN del rol espe_app (postgresql+psycopg://espe_app:...@host/db)

También acepta DATABASE_URL si ya apunta a espe_app. Sale con código 1 si falla.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.roles import verify_app_role  # noqa: E402


def main() -> int:
    app_url = os.getenv("ESPE_APP_URL") or os.getenv("DATABASE_URL")
    if not app_url:
        print("Defina ESPE_APP_URL (o DATABASE_URL de espe_app)", file=sys.stderr)
        return 2
    result = verify_app_role(app_url)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
