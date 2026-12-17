"""Guarda la evidencia académica y documental de cada expediente."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_evidencia_revision"
down_revision = "0005_cripto_perfiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "expedientes", sa.Column("evidencia_revision", JSONB(), nullable=True),
        schema="expedientes",
    )


def downgrade() -> None:
    op.drop_column("expedientes", "evidencia_revision", schema="expedientes")
