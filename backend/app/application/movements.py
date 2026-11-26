"""Lagerbewegungen: Wareneingang, Warenausgang, Umlagerung.

Bestand und Buchung werden in EINER Transaktion geändert. Die betroffenen
Bestandszeilen werden per SELECT … FOR UPDATE gesperrt, damit parallele
Buchungen den Bestand nicht verfälschen können.
"""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.application import access, audit
from app.domain.entities import CurrentUser
from app.domain.enums import AccessLevel, MovementType
from app.domain.errors import ConflictError, NotFoundError, RuleViolationError
from app.infrastructure.db.models import Article, Stock, StockMovement, StorageLocation


def _locked_stock(db: Session, article_id: int, location_id: int) -> Stock:
    # Zeile bei Bedarf anlegen (konkurrenzsicher), danach sperren
    db.execute(
        pg_insert(Stock)
        .values(article_id=article_id, storage_location_id=location_id, quantity=0)
        .on_conflict_do_nothing(constraint="uq_stock_article_location")
    )
    return db.scalars(
        select(Stock)
        .where(Stock.article_id == article_id, Stock.storage_location_id == location_id)
        # of=Stock: nur die Bestandszeile sperren – der mitgeladene Lagerort hängt per
        # OUTER JOIN an der Abfrage, und den kann PostgreSQL nicht FOR UPDATE sperren
        .with_for_update(of=Stock)
    ).one()


def _require_location(db: Session, location_id: int | None, label: str) -> StorageLocation:
    if location_id is None:
        raise RuleViolationError(f"{label} muss angegeben werden")
    location = db.get(StorageLocation, location_id)
    if location is None:
        raise RuleViolationError(f"{label} existiert nicht")
    return location


def apply_movement(
    db: Session,
    user: CurrentUser,
    *,
    movement_type: MovementType,
    article: Article,
    quantity: int,
    source_location_id: int | None,
    target_location_id: int | None,
    reference: str | None,
    note: str | None,
) -> StockMovement:
    """Bucht eine Bewegung, OHNE zu committen (Aufrufer bestimmt die Transaktionsgrenze)."""
    if quantity <= 0:
        raise RuleViolationError("Menge muss größer als 0 sein")
    if not article.is_active:
        raise RuleViolationError("Auf deaktivierte Artikel kann nicht gebucht werden")

    source = target = None
    if movement_type in (MovementType.OUT, MovementType.TRANSFER):
        source = _require_location(db, source_location_id, "Quell-Lagerort")
    if movement_type in (MovementType.IN, MovementType.TRANSFER):
        target = _require_location(db, target_location_id, "Ziel-Lagerort")
        if not target.is_active:
            raise RuleViolationError("Ziel-Lagerort ist deaktiviert")
    if source and target and source.id == target.id:
        raise RuleViolationError("Quell- und Ziel-Lagerort müssen sich unterscheiden")
    # Buchen erfordert die Stufe "ändernd" an jedem beteiligten Standort
    for location in (source, target):
        if location is not None:
            access.require(user, location.site_id, AccessLevel.WRITE, f"Buchen am Standort {location.site.code}")

    # Sperren immer in aufsteigender ID-Reihenfolge anfordern → keine Deadlocks
    locked = {
        loc.id: _locked_stock(db, article.id, loc.id)
        for loc in sorted((x for x in (source, target) if x), key=lambda x: x.id)
    }
    if source:
        stock = locked[source.id]
        if stock.quantity < quantity:
            raise ConflictError(
                f"Bestand am Lagerort {source.label} reicht nicht aus "
                f"(vorhanden: {stock.quantity}, angefordert: {quantity})"
            )
        stock.quantity -= quantity
    if target:
        locked[target.id].quantity += quantity

    movement = StockMovement(
        type=movement_type.value,
        article_id=article.id,
        quantity=quantity,
        source_location_id=source.id if source else None,
        target_location_id=target.id if target else None,
        reference=reference or None,
        note=note or None,
        username=user.username,
    )
    db.add(movement)
    db.flush()
    audit.record(
        db,
        user,
        f"movement_{movement_type.value}",
        "article",
        article.id,
        {
            "movement_id": movement.id,
            "quantity": quantity,
            "source": source.label if source else None,
            "target": target.label if target else None,
            "reference": reference,
        },
    )
    return movement


def book_movement(
    db: Session,
    user: CurrentUser,
    *,
    movement_type: MovementType,
    article_id: int,
    quantity: int,
    source_location_id: int | None,
    target_location_id: int | None,
    reference: str | None,
    note: str | None,
) -> StockMovement:
    article = db.get(Article, article_id)
    if article is None:
        raise NotFoundError("Artikel nicht gefunden")
    movement = apply_movement(
        db,
        user,
        movement_type=movement_type,
        article=article,
        quantity=quantity,
        source_location_id=source_location_id,
        target_location_id=target_location_id,
        reference=reference,
        note=note,
    )
    db.commit()
    db.refresh(movement)
    return movement


def list_movements(
    db: Session,
    *,
    article_id: int | None = None,
    movement_type: MovementType | None = None,
    site_id: int | None = None,
    username: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sites: frozenset[int] | None = None,
) -> tuple[list[StockMovement], int]:
    conds = []
    if sites is not None:
        # Nur Bewegungen, die mindestens einen sichtbaren Standort berühren
        visible = select(StorageLocation.id).where(StorageLocation.site_id.in_(sites))
        conds.append(StockMovement.source_location_id.in_(visible) | StockMovement.target_location_id.in_(visible))
    if article_id:
        conds.append(StockMovement.article_id == article_id)
    if movement_type:
        conds.append(StockMovement.type == movement_type.value)
    if username:
        conds.append(StockMovement.username == username.lower())
    if site_id:
        site_locations = select(StorageLocation.id).where(StorageLocation.site_id == site_id)
        conds.append(
            StockMovement.source_location_id.in_(site_locations) | StockMovement.target_location_id.in_(site_locations)
        )
    total = db.scalar(select(func.count(StockMovement.id)).where(*conds)) or 0
    items = db.scalars(
        select(StockMovement)
        .where(*conds)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total
