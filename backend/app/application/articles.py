"""Anwendungsfälle der Artikelverwaltung."""

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.application import audit, movements
from app.domain.entities import CurrentUser
from app.domain.enums import MovementType
from app.domain.errors import ConflictError, NotFoundError, RuleViolationError
from app.infrastructure.db.models import (
    Article,
    Category,
    Manufacturer,
    Stock,
    StockMovement,
    StorageLocation,
)

AUDITED_FIELDS = (
    "article_number",
    "name",
    "category_id",
    "manufacturer_id",
    "description",
    "serial_number",
    "cable_length_m",
    "unit",
    "min_stock",
    "notes",
    "attributes",
    "is_active",
)
NULLABLE_FIELDS = {"manufacturer_id", "description", "serial_number", "cable_length_m", "notes"}


def _total_stock_subquery(sites: frozenset[int] | None = None):
    """Gesamtbestand je Artikel – bei eingeschränkter Sicht nur über die sichtbaren Standorte."""
    stmt = select(Stock.article_id, func.sum(Stock.quantity).label("total"))
    if sites is not None:
        stmt = stmt.join(StorageLocation, StorageLocation.id == Stock.storage_location_id).where(
            StorageLocation.site_id.in_(sites)
        )
    return stmt.group_by(Stock.article_id).subquery()


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_conditions(q: str) -> list[Any]:
    """Alle Suchbegriffe müssen treffen (UND). Pro Begriff: Volltextindex mit
    Präfixsuche ODER Teilstring in Artikelnummer, Bezeichnung, Seriennummer, Hersteller."""
    conds = []
    for term in q.split()[:8]:
        pattern = _like(term)
        alternatives = [
            Article.article_number.ilike(pattern),
            Article.name.ilike(pattern),
            Article.serial_number.ilike(pattern),
            Article.manufacturer.has(Manufacturer.name.ilike(pattern)),
        ]
        if re.fullmatch(r"[0-9A-Za-zÄÖÜäöüß]+", term):
            alternatives.append(Article.search_vector.op("@@")(func.to_tsquery("simple", f"{term}:*")))
        conds.append(or_(*alternatives))
    return conds


def list_articles(
    db: Session,
    *,
    q: str | None = None,
    category_id: int | None = None,
    manufacturer_id: int | None = None,
    site_id: int | None = None,
    include_inactive: bool = False,
    below_min: bool = False,
    page: int = 1,
    page_size: int = 50,
    sites: frozenset[int] | None = None,
) -> tuple[list[tuple[Article, int]], int]:
    totals = _total_stock_subquery(sites)
    total_col = func.coalesce(totals.c.total, 0)

    conds: list[Any] = []
    if q and q.strip():
        conds.extend(_search_conditions(q.strip()))
    if category_id:
        conds.append(Article.category_id == category_id)
    if manufacturer_id:
        conds.append(Article.manufacturer_id == manufacturer_id)
    if site_id and sites is not None and site_id not in sites:
        return [], 0
    if site_id:
        conds.append(
            Article.id.in_(
                select(Stock.article_id)
                .join(StorageLocation, StorageLocation.id == Stock.storage_location_id)
                .where(StorageLocation.site_id == site_id, Stock.quantity > 0)
            )
        )
    if not include_inactive:
        conds.append(Article.is_active.is_(True))
    if below_min:
        conds.append(total_col < Article.min_stock)

    count_stmt = (
        select(func.count(Article.id))
        .select_from(Article)
        .outerjoin(totals, totals.c.article_id == Article.id)
        .where(*conds)
    )
    total = db.scalar(count_stmt) or 0

    stmt = (
        select(Article, total_col.label("total_stock"))
        .outerjoin(totals, totals.c.article_id == Article.id)
        .where(*conds)
        .order_by(Article.article_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = [(article, int(total_stock)) for article, total_stock in db.execute(stmt).all()]
    return rows, total


def get_article(db: Session, article_id: int) -> Article:
    article = db.scalar(
        select(Article)
        .where(Article.id == article_id)
        .options(selectinload(Article.stocks))
        # Bestände werden auch per Core-SQL geändert → immer frisch laden
        .execution_options(populate_existing=True)
    )
    if article is None:
        raise NotFoundError("Artikel nicht gefunden")
    return article


def _check_references(db: Session, category_id: int | None, manufacturer_id: int | None) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise RuleViolationError("Kategorie existiert nicht")
    if manufacturer_id is not None and db.get(Manufacturer, manufacturer_id) is None:
        raise RuleViolationError("Hersteller existiert nicht")


def _check_number_unique(db: Session, article_number: str, exclude_id: int | None = None) -> None:
    stmt = select(Article.id).where(func.lower(Article.article_number) == article_number.lower())
    if exclude_id is not None:
        stmt = stmt.where(Article.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise ConflictError(f"Artikelnummer {article_number} ist bereits vergeben")


def create_article(
    db: Session,
    user: CurrentUser,
    data: dict[str, Any],
    *,
    initial_stock: int = 0,
    storage_location_id: int | None = None,
    commit: bool = True,
) -> Article:
    _check_references(db, data.get("category_id"), data.get("manufacturer_id"))
    _check_number_unique(db, data["article_number"])
    if initial_stock > 0 and storage_location_id is None:
        raise RuleViolationError("Für einen Anfangsbestand muss ein Lagerort angegeben werden")

    article = Article(**data)
    db.add(article)
    db.flush()
    audit.record(db, user, "create", "article", article.id, {"new": data})

    if initial_stock > 0:
        # Anfangsbestand wird als regulärer Wareneingang gebucht (nachvollziehbar)
        movements.apply_movement(
            db,
            user,
            movement_type=MovementType.IN,
            article=article,
            quantity=initial_stock,
            source_location_id=None,
            target_location_id=storage_location_id,
            reference="Anfangsbestand",
            note=None,
        )
    if not commit:
        return article
    db.commit()
    return get_article(db, article.id)


def update_article(
    db: Session, user: CurrentUser, article_id: int, data: dict[str, Any], *, commit: bool = True
) -> tuple[Article, bool]:
    """Liefert den Artikel und ob sich etwas geändert hat."""
    article = get_article(db, article_id)
    _check_references(db, data.get("category_id"), data.get("manufacturer_id"))
    if "article_number" in data:
        _check_number_unique(db, data["article_number"], exclude_id=article.id)

    changes: dict[str, Any] = {}
    for field in AUDITED_FIELDS:
        if field in data and data[field] is None and field not in NULLABLE_FIELDS:
            continue  # Pflichtfelder können nicht geleert werden
        if field in data and getattr(article, field) != data[field]:
            changes[field] = {"old": getattr(article, field), "new": data[field]}
            setattr(article, field, data[field])

    if changes:
        action = "update"
        if set(changes) == {"is_active"}:
            action = "activate" if article.is_active else "deactivate"
        audit.record(db, user, action, "article", article.id, changes)
        if commit:
            db.commit()
        else:
            db.flush()
    return (get_article(db, article.id) if commit else article), bool(changes)


def delete_article(db: Session, user: CurrentUser, article_id: int) -> None:
    """Endgültiges Löschen (nur Administratoren). Artikel mit Bestand oder
    Buchungshistorie werden nicht gelöscht, sondern müssen deaktiviert werden."""
    article = get_article(db, article_id)
    if sum(s.quantity for s in article.stocks) > 0:
        raise ConflictError("Artikel hat noch Bestand – bitte zuerst ausbuchen oder deaktivieren")
    has_movements = db.scalar(select(StockMovement.id).where(StockMovement.article_id == article.id).limit(1))
    if has_movements is not None:
        raise ConflictError("Artikel hat eine Buchungshistorie – bitte deaktivieren statt löschen")

    snapshot = {field: getattr(article, field) for field in AUDITED_FIELDS}
    audit.record(db, user, "delete", "article", article.id, {"deleted": snapshot})
    db.delete(article)
    db.commit()
