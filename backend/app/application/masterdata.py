"""Stammdaten: Standorte, Lagerorte, Kategorien, Hersteller.

Stammdaten werden nicht gelöscht, sondern deaktiviert – so bleiben Historie
und Audit-Trail konsistent. Ausnahmen: Kategorien ohne Artikel sowie Lagerorte und
Standorte ohne Bestand und ohne Buchungen lassen sich löschen.
"""

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application import audit
from app.domain.entities import CurrentUser
from app.domain.errors import ConflictError, NotFoundError
from app.infrastructure.db.models import (
    AccessRule,
    Article,
    Base,
    Category,
    Site,
    Stock,
    StockMovement,
    StorageLocation,
)


def create[T: Base](db: Session, user: CurrentUser, model: type[T], entity_type: str, data: dict[str, Any]) -> T:
    obj = model(**data)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Eintrag existiert bereits oder verweist auf ungültige Daten") from exc
    audit.record(db, user, "create", entity_type, obj.id, {"new": data})  # type: ignore[attr-defined]
    db.commit()
    db.refresh(obj)
    return obj


def update[T: Base](
    db: Session, user: CurrentUser, model: type[T], entity_type: str, obj_id: int, data: dict[str, Any]
) -> T:
    obj = db.get(model, obj_id)
    if obj is None:
        raise NotFoundError("Eintrag nicht gefunden")
    changes = {}
    for field, value in data.items():
        if getattr(obj, field) != value:
            changes[field] = {"old": getattr(obj, field), "new": value}
            setattr(obj, field, value)
    if changes:
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Eintrag existiert bereits oder verweist auf ungültige Daten") from exc
        audit.record(db, user, "update", entity_type, obj_id, changes)
        db.commit()
        db.refresh(obj)
    return obj


def article_counts(db: Session) -> dict[int, int]:
    """Anzahl der Artikel je Kategorie – deaktivierte Artikel eingeschlossen."""
    rows = db.execute(select(Article.category_id, func.count(Article.id)).group_by(Article.category_id))
    return {category_id: count for category_id, count in rows}


def delete_category(db: Session, user: CurrentUser, category_id: int) -> None:
    """Endgültiges Löschen – nur, wenn kein Artikel mehr auf die Kategorie verweist.

    Auch deaktivierte Artikel zählen: Sie behalten ihre Kategorie und ihre Historie.
    """
    category = db.get(Category, category_id)
    if category is None:
        raise NotFoundError("Eintrag nicht gefunden")
    total = db.scalar(select(func.count(Article.id)).where(Article.category_id == category_id)) or 0
    if total:
        inactive = (
            db.scalar(
                select(func.count(Article.id)).where(Article.category_id == category_id, Article.is_active.is_(False))
            )
            or 0
        )
        detail = f" (davon {inactive} deaktiviert)" if inactive else ""
        raise ConflictError(
            f"Kategorie „{category.name}“ enthält noch {total} Artikel{detail} – "
            "bitte die Artikel zuerst einer anderen Kategorie zuordnen oder löschen"
        )
    snapshot = {"name": category.name, "description": category.description, "is_active": category.is_active}
    audit.record(db, user, "delete", "category", category.id, {"deleted": snapshot})
    db.delete(category)
    try:
        db.commit()
    except IntegrityError as exc:  # gleichzeitig ein Artikel angelegt – der Fremdschlüssel verhindert das Löschen
        db.rollback()
        raise ConflictError("Kategorie wird inzwischen von einem Artikel verwendet") from exc


# --- Lagerorte und Standorte löschen ---------------------------------------------
#
# Ein Lagerort lässt sich nur löschen, wenn dort nichts liegt und nie gebucht wurde: Die
# Buchungshistorie verweist auf ihn und ist unveränderlich. Mit Historie bleibt nur Deaktivieren.


def location_usage(db: Session) -> dict[int, tuple[int, bool]]:
    """Je Lagerort: Anzahl Artikel mit Bestand und ob es Buchungen gibt."""
    usage: dict[int, tuple[int, bool]] = {}
    counts = db.execute(
        select(Stock.storage_location_id, func.count(func.distinct(Stock.article_id)))
        .where(Stock.quantity > 0)
        .group_by(Stock.storage_location_id)
    )
    for location_id, count in counts:
        usage[location_id] = (count, False)
    booked = select(StockMovement.source_location_id.label("loc")).union(
        select(StockMovement.target_location_id.label("loc"))
    )
    for (location_id,) in db.execute(booked):
        if location_id is not None:
            usage[location_id] = (usage.get(location_id, (0, False))[0], True)
    return usage


def site_usage(db: Session, usage: dict[int, tuple[int, bool]] | None = None) -> dict[int, tuple[int, bool]]:
    """Je Standort: Artikel mit Bestand über alle Lagerorte und ob es dort Buchungen gibt."""
    usage = usage if usage is not None else location_usage(db)
    result: dict[int, tuple[int, bool]] = {}
    for location_id, site_id in db.execute(select(StorageLocation.id, StorageLocation.site_id)):
        count, booked = usage.get(location_id, (0, False))
        total, any_booked = result.get(site_id, (0, False))
        result[site_id] = (total + count, any_booked or booked)
    return result


def _check_location_empty(location: StorageLocation, usage: dict[int, tuple[int, bool]]) -> None:
    count, booked = usage.get(location.id, (0, False))
    name = f"{location.site.code} / {location.name}"
    if count:
        raise ConflictError(f"Am Lagerort „{name}“ liegen noch {count} Artikel – bitte zuerst ausbuchen oder umlagern")
    if booked:
        raise ConflictError(
            f"Am Lagerort „{name}“ wurde bereits gebucht; die Buchungshistorie verweist darauf. "
            "Bitte deaktivieren statt löschen."
        )


def _remove_location(db: Session, location: StorageLocation) -> None:
    # Bestandszeilen mit Menge 0 sind nur Zwischenstand, keine Historie
    db.execute(delete(Stock).where(Stock.storage_location_id == location.id))
    db.delete(location)


def _commit_delete(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # gleichzeitig gebucht – die Fremdschlüssel verhindern das Löschen
        db.rollback()
        raise ConflictError("Der Eintrag wird inzwischen verwendet und kann nicht gelöscht werden") from exc


def delete_storage_location(db: Session, user: CurrentUser, location: StorageLocation) -> None:
    _check_location_empty(location, location_usage(db))
    snapshot = {"site": location.site.code, "name": location.name, "description": location.description}
    audit.record(db, user, "delete", "storage_location", location.id, {"deleted": snapshot})
    _remove_location(db, location)
    _commit_delete(db)


def delete_site(db: Session, user: CurrentUser, site_id: int) -> None:
    """Löscht einen Standort samt Lagerorten und Berechtigungsregeln – nur, wenn alle Lagerorte leer
    und ohne Buchungen sind."""
    site = db.get(Site, site_id)
    if site is None:
        raise NotFoundError("Eintrag nicht gefunden")
    usage = location_usage(db)
    locations = list(site.storage_locations)
    for location in locations:
        _check_location_empty(location, usage)
    rules = db.scalar(select(func.count(AccessRule.id)).where(AccessRule.site_id == site.id)) or 0
    snapshot = {
        "code": site.code,
        "name": site.name,
        "address": site.address,
        "storage_locations": [location.name for location in locations],
        "access_rules": rules,
    }
    audit.record(db, user, "delete", "site", site.id, {"deleted": snapshot})
    for location in locations:
        _remove_location(db, location)
    db.flush()
    db.delete(site)  # Berechtigungsregeln des Standorts entfernt die Datenbank (ON DELETE CASCADE)
    _commit_delete(db)
