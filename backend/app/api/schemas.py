"""Pydantic-Schemas der REST-API (bilden zugleich die OpenAPI-Dokumentation)."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.entities import CurrentUser
from app.domain.enums import MovementType, Role
from app.infrastructure.db.models import AccessRule, Article, StockMovement, StorageLocation


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Anmeldung -----------------------------------------------------------------


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class AccessOut(BaseModel):
    """Wirksame Rechte: Stufe je Standort (none | read | write | admin)."""

    global_admin: bool
    default_level: str
    sites: dict[int, str]


class UserOut(BaseModel):
    username: str
    display_name: str
    email: str | None
    role: Role
    access: AccessOut

    @classmethod
    def from_user(cls, user: CurrentUser) -> "UserOut":
        return cls(
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            role=user.role,
            access=AccessOut(
                global_admin=user.access.global_admin,
                default_level=user.access.default.key,
                sites={site_id: level.key for site_id, level in user.access.sites.items()},
            ),
        )


class LoginResponse(BaseModel):
    # Das Sitzungstoken steht nicht in der Antwort, sondern nur im HttpOnly-Cookie
    user: UserOut


class SessionOut(OrmModel):
    id: int
    username: str
    display_name: str
    role: Role
    auth_via: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    client_ip: str | None
    user_agent: str | None
    current: bool = False


class AuthConfigOut(BaseModel):
    ldap: bool
    entra: bool
    # true, wenn ein lokaler Administrator eingerichtet ist (Anmeldung mit Benutzername und Passwort)
    local: bool = False
    notice: str = ""


# --- Stammdaten ----------------------------------------------------------------


class SiteIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=120)
    address: str | None = None


class SiteUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = None
    is_active: bool | None = None


class SiteOut(OrmModel):
    id: int
    code: str
    name: str
    address: str | None
    is_active: bool
    # Artikel mit Bestand an den Lagerorten des Standorts und ob dort je gebucht wurde (fürs Löschen)
    article_count: int = 0
    has_history: bool = False


class StorageLocationIn(BaseModel):
    site_id: int
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None


class StorageLocationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    is_active: bool | None = None


class StorageLocationOut(BaseModel):
    id: int
    site_id: int
    site_code: str
    site_name: str
    name: str
    description: str | None
    is_active: bool
    # Artikel mit Bestand an diesem Lagerort und ob hier je gebucht wurde (fürs Löschen)
    article_count: int = 0
    has_history: bool = False

    @classmethod
    def from_model(cls, loc: StorageLocation, usage: tuple[int, bool] = (0, False)) -> "StorageLocationOut":
        return cls(
            id=loc.id,
            site_id=loc.site_id,
            site_code=loc.site.code,
            site_name=loc.site.name,
            name=loc.name,
            description=loc.description,
            is_active=loc.is_active,
            article_count=usage[0],
            has_history=usage[1],
        )


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    is_active: bool | None = None


class CategoryOut(OrmModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    article_count: int = 0


class ManufacturerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ManufacturerOut(OrmModel):
    id: int
    name: str


# --- Artikel -------------------------------------------------------------------


class ArticleBase(BaseModel):
    article_number: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category_id: int
    manufacturer_id: int | None = None
    description: str | None = None
    serial_number: str | None = Field(default=None, max_length=120)
    cable_length_m: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)
    unit: str = Field(default="Stk", min_length=1, max_length=20)
    min_stock: int = Field(default=0, ge=0)
    notes: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class ArticleCreate(ArticleBase):
    # Optionaler Anfangsbestand: wird als Wareneingang am angegebenen Lagerort gebucht
    initial_stock: int = Field(default=0, ge=0)
    storage_location_id: int | None = None


class ArticleUpdate(BaseModel):
    article_number: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category_id: int | None = None
    manufacturer_id: int | None = None
    description: str | None = None
    serial_number: str | None = Field(default=None, max_length=120)
    cable_length_m: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    min_stock: int | None = Field(default=None, ge=0)
    notes: str | None = None
    attributes: dict[str, Any] | None = None
    is_active: bool | None = None


class StockOut(BaseModel):
    storage_location_id: int
    storage_location_name: str
    site_id: int
    site_code: str
    site_name: str
    quantity: int


class ArticleOut(BaseModel):
    id: int
    article_number: str
    name: str
    category_id: int
    category_name: str
    manufacturer_id: int | None
    manufacturer_name: str | None
    description: str | None
    serial_number: str | None
    cable_length_m: float | None
    unit: str
    min_stock: int
    notes: str | None
    attributes: dict[str, Any]
    is_active: bool
    total_stock: int
    below_min: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def fields_from(cls, article: Article, total_stock: int) -> dict[str, Any]:
        return {
            "id": article.id,
            "article_number": article.article_number,
            "name": article.name,
            "category_id": article.category_id,
            "category_name": article.category.name,
            "manufacturer_id": article.manufacturer_id,
            "manufacturer_name": article.manufacturer.name if article.manufacturer else None,
            "description": article.description,
            "serial_number": article.serial_number,
            "cable_length_m": article.cable_length_m,
            "unit": article.unit,
            "min_stock": article.min_stock,
            "notes": article.notes,
            "attributes": article.attributes or {},
            "is_active": article.is_active,
            "total_stock": total_stock,
            "below_min": total_stock < article.min_stock,
            "created_at": article.created_at,
            "updated_at": article.updated_at,
        }

    @classmethod
    def from_model(cls, article: Article, total_stock: int) -> "ArticleOut":
        return cls(**cls.fields_from(article, total_stock))


class ArticleDetail(ArticleOut):
    stocks: list[StockOut]

    @classmethod
    def from_detail(cls, article: Article, sites: frozenset[int] | None = None) -> "ArticleDetail":
        """sites: sichtbare Standorte (None = alle) – Bestände anderer Standorte bleiben verborgen."""
        visible = [s for s in article.stocks if sites is None or s.storage_location.site_id in sites]
        stocks = [
            StockOut(
                storage_location_id=s.storage_location_id,
                storage_location_name=s.storage_location.name,
                site_id=s.storage_location.site_id,
                site_code=s.storage_location.site.code,
                site_name=s.storage_location.site.name,
                quantity=s.quantity,
            )
            for s in sorted(visible, key=lambda s: s.storage_location.label)
            if s.quantity > 0
        ]
        total = sum(s.quantity for s in visible)
        return cls(**cls.fields_from(article, total), stocks=stocks)


class ArticlePage(BaseModel):
    items: list[ArticleOut]
    total: int


# --- Lagerbewegungen -----------------------------------------------------------


class MovementCreate(BaseModel):
    type: MovementType
    article_id: int
    quantity: int = Field(gt=0)
    source_location_id: int | None = None
    target_location_id: int | None = None
    reference: str | None = Field(default=None, max_length=120)
    note: str | None = None


class MovementOut(BaseModel):
    id: int
    type: MovementType
    article_id: int
    article_number: str
    article_name: str
    quantity: int
    unit: str
    source: str | None
    target: str | None
    reference: str | None
    note: str | None
    username: str
    created_at: datetime

    @classmethod
    def from_model(cls, m: StockMovement) -> "MovementOut":
        return cls(
            id=m.id,
            type=MovementType(m.type),
            article_id=m.article_id,
            article_number=m.article.article_number,
            article_name=m.article.name,
            quantity=m.quantity,
            unit=m.article.unit,
            source=m.source_location.label if m.source_location else None,
            target=m.target_location.label if m.target_location else None,
            reference=m.reference,
            note=m.note,
            username=m.username,
            created_at=m.created_at,
        )


class MovementPage(BaseModel):
    items: list[MovementOut]
    total: int


# --- Dashboard und Audit -------------------------------------------------------


class SiteStock(BaseModel):
    site_id: int
    code: str
    name: str
    quantity: int
    article_count: int


class CategoryStock(BaseModel):
    category_id: int
    name: str
    quantity: int
    article_count: int


class DashboardOut(BaseModel):
    article_count: int
    below_min_count: int
    below_min: list[ArticleOut]
    recent_movements: list[MovementOut]
    stock_by_site: list[SiteStock]
    stock_by_category: list[CategoryStock]


class AuditOut(OrmModel):
    id: int
    created_at: datetime
    username: str
    action: str
    entity_type: str
    entity_id: str | None
    # Lesbarer Name des Objekts (z. B. Artikelnummer und Bezeichnung); leer, wenn es nicht mehr existiert
    entity_label: str | None = None
    changes: dict[str, Any]


class AuditFacets(BaseModel):
    usernames: list[str]
    entity_types: list[str]
    actions: list[str]


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int


class HealthOut(BaseModel):
    status: str
    version: str


# --- Import und Export ---------------------------------------------------------


class ImportRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2_000_000, description="Inhalt der CSV-Datei")
    dry_run: bool = Field(default=True, description="nur prüfen, nichts speichern")


class ImportMessage(BaseModel):
    line: int
    article_number: str | None
    message: str


class ImportReport(BaseModel):
    dry_run: bool
    committed: bool
    rows: int
    created: int
    updated: int
    unchanged: int
    stock_booked: int
    new_categories: list[str]
    new_manufacturers: list[str]
    errors: list[ImportMessage]
    warnings: list[ImportMessage]


# --- Lager-Berechtigungen, Einstellungen, P-touch -------------------------------


class AccessRuleIn(BaseModel):
    subject_type: Literal["user", "group"]
    subject: str = Field(
        min_length=1, max_length=400, description="Anmeldename bzw. Gruppe (DN, App-Rolle, Gruppen-ID)"
    )
    label: str | None = Field(default=None, max_length=200)
    site_id: int | None = Field(default=None, description="leer = alle Standorte")
    level: Literal["none", "read", "write", "admin"]


class AccessRuleOut(BaseModel):
    id: int
    subject_type: str
    subject: str
    label: str | None
    site_id: int | None
    site_code: str | None
    level: str
    created_by: str
    created_at: datetime

    @classmethod
    def from_model(cls, rule: AccessRule) -> "AccessRuleOut":
        return cls(
            id=rule.id,
            subject_type=rule.subject_type,
            subject=rule.subject,
            label=rule.label,
            site_id=rule.site_id,
            site_code=rule.site.code if rule.site else None,
            level=rule.level,
            created_by=rule.created_by,
            created_at=rule.created_at,
        )


class SubjectOut(BaseModel):
    subject: str
    label: str


class KnownSubjectsOut(BaseModel):
    users: list[SubjectOut]
    groups: list[SubjectOut]


class AppSettingsModel(BaseModel):
    # Adresse, die in die QR-Codes der Etiketten geschrieben wird (leer = Adresse des Aufrufs)
    label_base_url: str = Field(default="", max_length=200)
    # Standardformat auf der Etikettenseite
    label_format: str = Field(default="a4-3x8", max_length=40)
    # P-touch: Bandbreite in mm und (optional) Druckername, wie er in Windows heißt
    ptouch_tape_mm: Literal[12, 18, 24, 36] = 24
    ptouch_printer: str = Field(default="", max_length=120)


class PtouchRequest(BaseModel):
    article_ids: list[int] = Field(min_length=1, max_length=500)
    format: Literal["lbx", "csv"] = "lbx"
    base_url: str = Field(default="", max_length=200, description="Adresse für den QR-Code, falls keine hinterlegt ist")
