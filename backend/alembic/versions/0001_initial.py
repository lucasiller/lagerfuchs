"""Initiales Schema

Revision ID: 0001
Revises:
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SEARCH_EXPR = (
    "to_tsvector('simple', coalesce(article_number, '') || ' ' || coalesce(name, '') || ' ' || "
    "coalesce(description, '') || ' ' || coalesce(serial_number, '') || ' ' || coalesce(notes, ''))"
)

DEFAULT_CATEGORIES = [
    "Netzwerkkabel",
    "DAC-Kabel",
    "Fibre-Channel-Kabel",
    "SFP-Module",
    "Transceiver",
    "Serverkomponenten",
    "Storage-Komponenten",
    "Ersatzteile",
    "Zubehör",
    "Werkzeuge",
]


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("address", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "storage_locations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("site_id", sa.Integer, sa.ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("site_id", "name", name="uq_storage_locations_site_name"),
    )
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("description", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "manufacturers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
    )
    op.create_table(
        "articles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("article_number", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("manufacturer_id", sa.Integer, sa.ForeignKey("manufacturers.id", ondelete="RESTRICT")),
        sa.Column("description", sa.Text),
        sa.Column("serial_number", sa.String(120)),
        sa.Column("cable_length_m", sa.Numeric(8, 2)),
        sa.Column("unit", sa.String(20), nullable=False, server_default="Stk"),
        sa.Column("min_stock", sa.Integer, nullable=False, server_default="0"),
        sa.Column("notes", sa.Text),
        sa.Column("attributes", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("search_vector", postgresql.TSVECTOR, sa.Computed(SEARCH_EXPR, persisted=True)),
        sa.CheckConstraint("min_stock >= 0", name="ck_articles_min_stock"),
    )
    op.create_index("ix_articles_search_vector", "articles", ["search_vector"], postgresql_using="gin")
    op.create_index("ix_articles_category_id", "articles", ["category_id"])
    op.create_index("ix_articles_manufacturer_id", "articles", ["manufacturer_id"])

    op.create_table(
        "stock",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("article_id", sa.Integer, sa.ForeignKey("articles.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "storage_location_id",
            sa.Integer,
            sa.ForeignKey("storage_locations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("article_id", "storage_location_id", name="uq_stock_article_location"),
        sa.CheckConstraint("quantity >= 0", name="ck_stock_quantity"),
    )
    op.create_index("ix_stock_storage_location_id", "stock", ["storage_location_id"])

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("article_id", sa.Integer, sa.ForeignKey("articles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("source_location_id", sa.Integer, sa.ForeignKey("storage_locations.id", ondelete="RESTRICT")),
        sa.Column("target_location_id", sa.Integer, sa.ForeignKey("storage_locations.id", ondelete="RESTRICT")),
        sa.Column("reference", sa.String(120)),
        sa.Column("note", sa.Text),
        sa.Column("username", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity > 0", name="ck_stock_movements_quantity"),
        sa.CheckConstraint("type in ('in', 'out', 'transfer')", name="ck_stock_movements_type"),
    )
    op.create_index("ix_stock_movements_article_id", "stock_movements", ["article_id"])
    op.create_index("ix_stock_movements_created_at", "stock_movements", ["created_at"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("username", sa.String(120), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(64)),
        sa.Column("changes", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])
    op.create_index("ix_audit_log_entity", "audit_log", ["entity_type", "entity_id"])

    op.bulk_insert(categories, [{"name": name} for name in DEFAULT_CATEGORIES])


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("stock_movements")
    op.drop_table("stock")
    op.drop_table("articles")
    op.drop_table("manufacturers")
    op.drop_table("categories")
    op.drop_table("storage_locations")
    op.drop_table("sites")
