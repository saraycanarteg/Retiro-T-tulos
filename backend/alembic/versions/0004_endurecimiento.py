"""endurecimiento post-verificación

Revision ID: 0004_endurecimiento
Revises: 0003_calendario
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_endurecimiento"
down_revision: Union[str, None] = "0003_calendario"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "carreras",
        sa.Column("director_id", sa.Uuid(), nullable=True),
        schema="expedientes",
    )
    op.create_index(
        "ix_carreras_director_id", "carreras", ["director_id"], schema="expedientes"
    )
    op.create_foreign_key(
        op.f("fk_carreras_director_id_usuarios"),
        "carreras",
        "usuarios",
        ["director_id"],
        ["id"],
        source_schema="expedientes",
        referent_schema="identidad",
        ondelete="SET NULL",
    )

    op.add_column(
        "cierres",
        sa.Column(
            "fuente",
            sa.String(length=200),
            server_default=sa.text("'manual'"),
            nullable=False,
        ),
        schema="agenda",
    )
    op.create_check_constraint(
        op.f("ck_cierres_fuente_no_vacia"),
        "cierres",
        "length(btrim(fuente)) > 0",
        schema="agenda",
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION agenda.validar_sede() RETURNS trigger AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_timezone_names WHERE name = NEW.zona_horaria
            ) THEN
                RAISE EXCEPTION 'zona horaria inválida' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'UPDATE' AND EXISTS (
                SELECT 1
                FROM agenda.cupos AS cu
                WHERE cu.sede_id = NEW.id AND (
                    EXTRACT(ISODOW FROM (cu.inicia_en AT TIME ZONE NEW.zona_horaria))
                        NOT BETWEEN 1 AND 5
                    OR (cu.inicia_en AT TIME ZONE NEW.zona_horaria)::time
                        < NEW.hora_apertura
                    OR (
                        (cu.inicia_en AT TIME ZONE NEW.zona_horaria)::time
                        + (cu.duracion_minutos * INTERVAL '1 minute')
                    ) > NEW.hora_cierre
                    OR (
                        (cu.inicia_en AT TIME ZONE NEW.zona_horaria)
                        + (cu.duracion_minutos * INTERVAL '1 minute')
                    )::date <> (cu.inicia_en AT TIME ZONE NEW.zona_horaria)::date
                )
            ) THEN
                RAISE EXCEPTION
                    'El nuevo horario o zona horaria deja cupos existentes fuera de la jornada'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_sedes_horario
        BEFORE INSERT OR UPDATE OF zona_horaria, hora_apertura, hora_cierre
        ON agenda.sedes
        FOR EACH ROW EXECUTE FUNCTION agenda.validar_sede()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_sedes_horario ON agenda.sedes")
    op.execute("DROP FUNCTION IF EXISTS agenda.validar_sede()")
    op.drop_constraint(
        op.f("ck_cierres_fuente_no_vacia"), "cierres", type_="check", schema="agenda"
    )
    op.drop_column("cierres", "fuente", schema="agenda")
    op.drop_constraint(
        op.f("fk_carreras_director_id_usuarios"),
        "carreras",
        type_="foreignkey",
        schema="expedientes",
    )
    op.drop_index("ix_carreras_director_id", table_name="carreras", schema="expedientes")
    op.drop_column("carreras", "director_id", schema="expedientes")
