"""Lager-Berechtigungen je Standort und zentrale Einstellungen

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("groups", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.create_table(
        "access_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("subject_type", sa.String(10), nullable=False),
        sa.Column("subject", sa.String(400), nullable=False),
        sa.Column("label", sa.String(200)),
        sa.Column("site_id", sa.Integer, sa.ForeignKey("sites.id", ondelete="CASCADE")),
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("subject_type in ('user', 'group')", name="ck_access_rules_subject_type"),
        sa.CheckConstraint("level in ('none', 'read', 'write', 'admin')", name="ck_access_rules_level"),
    )
    op.create_index("ix_access_rules_subject", "access_rules", ["subject"])
    # Je Benutzer/Gruppe höchstens eine Regel pro Standort und eine für "alle Standorte"
    op.execute(
        "CREATE UNIQUE INDEX uq_access_rules_subject_site ON access_rules (subject_type, subject, COALESCE(site_id, 0))"
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", postgresql.JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_table("access_rules")
    op.drop_column("sessions", "groups")
