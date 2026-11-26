"""Datenbankmodell (SQLAlchemy 2.0). Schemaänderungen immer per Alembic-Migration."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SEARCH_EXPR = (
    "to_tsvector('simple', coalesce(article_number, '') || ' ' || coalesce(name, '') || ' ' || "
    "coalesce(description, '') || ' ' || coalesce(serial_number, '') || ' ' || coalesce(notes, ''))"
)


class Base(DeclarativeBase):
    pass


class Site(Base):
    """Standort, z. B. ein Rechenzentrum."""

    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())

    storage_locations: Mapped[list["StorageLocation"]] = relationship(back_populates="site")


class StorageLocation(Base):
    """Lagerort innerhalb eines Standorts (Raum, Schrank, Regal …)."""

    __tablename__ = "storage_locations"
    __table_args__ = (UniqueConstraint("site_id", "name", name="uq_storage_locations_site_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())

    site: Mapped[Site] = relationship(back_populates="storage_locations", lazy="joined")

    @property
    def label(self) -> str:
        return f"{self.site.code} / {self.name}"


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class Manufacturer(Base):
    __tablename__ = "manufacturers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class Article(Base):
    __tablename__ = "articles"
    __table_args__ = (
        CheckConstraint("min_stock >= 0", name="ck_articles_min_stock"),
        Index("ix_articles_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_number: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    manufacturer_id: Mapped[int | None] = mapped_column(ForeignKey("manufacturers.id", ondelete="RESTRICT"), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    serial_number: Mapped[str | None] = mapped_column(String(120))
    cable_length_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    unit: Mapped[str] = mapped_column(String(20), server_default="Stk")
    min_stock: Mapped[int] = mapped_column(Integer, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    # Frei erweiterbare, kategoriespezifische Attribute (z. B. Wellenlänge, Steckertyp)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, Computed(SEARCH_EXPR, persisted=True))

    category: Mapped[Category] = relationship(lazy="joined")
    manufacturer: Mapped[Manufacturer | None] = relationship(lazy="joined")
    stocks: Mapped[list["Stock"]] = relationship(back_populates="article", cascade="all, delete-orphan")


class Stock(Base):
    """Aktueller Bestand eines Artikels an einem Lagerort."""

    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint("article_id", "storage_location_id", name="uq_stock_article_location"),
        CheckConstraint("quantity >= 0", name="ck_stock_quantity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    storage_location_id: Mapped[int] = mapped_column(
        ForeignKey("storage_locations.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, server_default="0")

    article: Mapped[Article] = relationship(back_populates="stocks")
    storage_location: Mapped[StorageLocation] = relationship(lazy="joined")


class StockMovement(Base):
    """Unveränderliche Buchung: Wareneingang, Warenausgang oder Umlagerung."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_stock_movements_quantity"),
        CheckConstraint("type in ('in', 'out', 'transfer')", name="ck_stock_movements_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    type: Mapped[str] = mapped_column(String(10))
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="RESTRICT"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    source_location_id: Mapped[int | None] = mapped_column(ForeignKey("storage_locations.id", ondelete="RESTRICT"))
    target_location_id: Mapped[int | None] = mapped_column(ForeignKey("storage_locations.id", ondelete="RESTRICT"))
    reference: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    article: Mapped[Article] = relationship(lazy="joined")
    source_location: Mapped[StorageLocation | None] = relationship(foreign_keys=[source_location_id], lazy="joined")
    target_location: Mapped[StorageLocation | None] = relationship(foreign_keys=[target_location_id], lazy="joined")


class AuditLog(Base):
    """Audit-Trail: wer hat wann was geändert."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity", "entity_type", "entity_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    username: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class UserSession(Base):
    """Serverseitige Sitzung. Im Browser liegt nur ein zufälliges Token (HttpOnly-Cookie),
    hier dessen SHA-256-Hash – so lassen sich Sitzungen jederzeit widerrufen."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    username: Mapped[str] = mapped_column(String(120), index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    auth_via: Mapped[str] = mapped_column(String(10))  # ldap | entra
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    role_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(String(120))
    client_ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    # Gruppen/App-Rollen des Kontos zum Zeitpunkt der Anmeldung bzw. der letzten Rollenprüfung
    groups: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


class AccessRule(Base):
    """Lager-Berechtigung: gibt einem Benutzer oder einer Verzeichnisgruppe eine Stufe
    für einen Standort (site_id) oder für alle Standorte (site_id leer)."""

    __tablename__ = "access_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_type: Mapped[str] = mapped_column(String(10))  # user | group
    subject: Mapped[str] = mapped_column(String(400), index=True)  # Anmeldename bzw. Gruppe, normalisiert
    label: Mapped[str | None] = mapped_column(String(200))  # Anzeigename zur Orientierung
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    level: Mapped[str] = mapped_column(String(10))  # none | read | write | admin
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    site: Mapped[Site | None] = relationship(lazy="joined")


class AppSetting(Base):
    """Zentrale Einstellungen der Anwendung (Schlüssel/Wert)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
