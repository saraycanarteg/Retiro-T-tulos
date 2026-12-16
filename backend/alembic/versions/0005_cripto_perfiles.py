"""perfiles criptográficos versionados (CR-08, R-30)

Revision ID: 0005_cripto_perfiles
Revises: 0004_endurecimiento
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0005_cripto_perfiles"
down_revision: Union[str, None] = "0004_endurecimiento"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "perfiles_criptograficos",
        sa.Column("profile_id", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column(
            "estado",
            sa.String(length=16),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column("definicion", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("aprobado_por", sa.Uuid(), nullable=True),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("activado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocado_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "profile_id ~ '^[a-z0-9-]+$'",
            name=op.f("ck_perfiles_criptograficos_profile_id_valido"),
        ),
        sa.CheckConstraint(
            "estado IN ('draft', 'active', 'deprecated', 'revoked')",
            name=op.f("ck_perfiles_criptograficos_estado_valido"),
        ),
        sa.CheckConstraint(
            "aprobado_por IS NULL OR creado_por IS NULL OR creado_por <> aprobado_por",
            name=op.f("ck_perfiles_criptograficos_aprobacion_dual"),
        ),
        sa.ForeignKeyConstraint(
            ["aprobado_por"],
            ["identidad.usuarios.id"],
            name=op.f("fk_perfiles_criptograficos_aprobado_por_usuarios"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["creado_por"],
            ["identidad.usuarios.id"],
            name=op.f("fk_perfiles_criptograficos_creado_por_usuarios"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("profile_id", name=op.f("pk_perfiles_criptograficos")),
        schema="expedientes",
    )
    op.create_index(
        "uq_perfil_cripto_activo",
        "perfiles_criptograficos",
        ["estado"],
        unique=True,
        schema="expedientes",
        postgresql_where=sa.text("estado = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_perfil_cripto_activo",
        table_name="perfiles_criptograficos",
        schema="expedientes",
        postgresql_where=sa.text("estado = 'active'"),
    )
    op.drop_table("perfiles_criptograficos", schema="expedientes")
