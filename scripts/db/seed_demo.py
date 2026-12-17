#!/usr/bin/env python3
"""Carga cuentas, carreras y expedientes sintéticos en PostgreSQL.

Usar DATABASE_ADMIN_URL (o DATABASE_MIGRATION_URL) y ESPE_DEMO_PASSWORD.
No usar contraseñas ni datos personales reales.
"""
import json
import os
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules.agenda.seed_demo import DEMO_END, DEMO_SITE, seed_demo_slots  # noqa: E402
from app.modules.auditoria.service import append_event  # noqa: E402
from app.modules.catalogo import CARRERAS_DEMO  # noqa: E402
from app.modules.demo_academics import CAREERS, STUDENT_SCENARIOS, demo_evidence  # noqa: E402
from app.modules.identidad.passwords import hash_password  # noqa: E402

DEMO_USERS = (
    *((name, "estudiante") for name in STUDENT_SCENARIOS),
    ("uar1", "uar"),
    ("uar2", "uar"),
    ("senescyt1", "senescyt"),
    *((director, "director") for _, director, _, _ in CAREERS),
)


def seed_user(session: Session, username: str, role: str, password_hash: str) -> str:
    uid = session.execute(
        text(
            "INSERT INTO identidad.usuarios (usuario, nombre_visible, password_hash, activo) "
            "VALUES (:username, :username, :password_hash, true) "
            "ON CONFLICT (usuario) DO UPDATE SET password_hash = EXCLUDED.password_hash, activo = true "
            "RETURNING id"
        ),
        {"username": username, "password_hash": password_hash},
    ).scalar_one()
    session.execute(
        text(
            "INSERT INTO identidad.roles_asignados (usuario_id, rol) "
            "VALUES (:uid, :role) ON CONFLICT DO NOTHING"
        ),
        {"uid": uid, "role": role},
    )
    return str(uid)


def seed_case(session: Session, career: str, career_id, student: str, student_id: str, scenario: str) -> dict:
    case_id = str(uuid5(NAMESPACE_URL, f"retiro-titulos/demo-v1/{career}/{scenario}"))
    evidence = demo_evidence(student, career)
    if evidence is None:
        raise ValueError(f"No hay datos demo para {student} en {career}")
    created = session.execute(
        text(
            "INSERT INTO expedientes.expedientes "
            "(id, estudiante_id, carrera_id, evidencia_revision) "
            "VALUES (CAST(:id AS uuid), CAST(:student AS uuid), :career, CAST(:evidence AS jsonb)) "
            "ON CONFLICT (id) DO NOTHING RETURNING id"
        ),
        {"id": case_id, "student": student_id, "career": career_id, "evidence": json.dumps(evidence)},
    ).scalar_one_or_none()
    if created is not None:
        append_event(
            session, tipo="solicitud_demo", actor_id=student_id, actor_rol="estudiante",
            expediente_id=case_id, datos={"carrera": career, "escenario": scenario},
        )
    return {"id": case_id, "carrera": career, "estudiante": student, "escenario": scenario}


def seed_catalog(session: Session) -> None:
    """Carreras elegibles para solicitar; no sobrescribe cambios hechos por UAR."""
    for career, ces_estado in CARRERAS_DEMO:
        session.execute(
            text(
                "INSERT INTO expedientes.carreras (nombre, ces_estado) "
                "VALUES (:career, :ces) ON CONFLICT (nombre) DO NOTHING"
            ),
            {"career": career, "ces": ces_estado},
        )


def seed_cases(session: Session, users: dict[str, str]) -> list[dict]:
    cases = []
    for career, director, _, _ in CAREERS:
        career_id = session.execute(
            text(
                "INSERT INTO expedientes.carreras AS c (nombre, director_id) "
                "VALUES (:career, CAST(:director AS uuid)) "
                "ON CONFLICT (nombre) DO UPDATE "
                "SET director_id = COALESCE(c.director_id, EXCLUDED.director_id) RETURNING id"
            ),
            {"career": career, "director": users[director]},
        ).scalar_one()
        scenarios = ["cumple", "pendiente"]
        if director == "director1":
            scenarios.extend(("sin-datos", "documentos"))
        for scenario in scenarios:
            student = f"estudiante.{scenario}"
            cases.append(seed_case(session, career, career_id, student, users[student], scenario))
    return cases


def main() -> int:
    admin = os.getenv("DATABASE_ADMIN_URL") or os.getenv("DATABASE_MIGRATION_URL")
    password = os.getenv("ESPE_DEMO_PASSWORD", "")
    if not admin or len(password) < 8:
        print("Defina DATABASE_ADMIN_URL y ESPE_DEMO_PASSWORD (mínimo 8 caracteres).", file=sys.stderr)
        return 2
    password_hash = hash_password(password)
    engine = create_engine(make_url(admin).set(drivername="postgresql+psycopg"))
    try:
        with Session(engine) as session, session.begin():
            users = {name: seed_user(session, name, role, password_hash) for name, role in DEMO_USERS}
            seed_catalog(session)
            cases = seed_cases(session, users)
            slots = seed_demo_slots(session)
            if slots:
                append_event(
                    session, tipo="cupos_demo_creados", actor_id="sistema", actor_rol="sistema",
                    datos={"sede": DEMO_SITE, "hasta": DEMO_END.isoformat(), "cantidad": slots},
                )
    finally:
        engine.dispose()
    accounts = [{"id": users[name], "usuario": name, "rol": role} for name, role in DEMO_USERS]
    print(json.dumps({"ok": True, "usuarios": accounts, "expedientes": cases, "cupos_nuevos": slots}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
