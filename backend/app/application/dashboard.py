"""Kennzahlen für das Dashboard."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import articles, movements
from app.infrastructure.db.models import Article, Category, Site, Stock, StorageLocation


def get_dashboard(db: Session, sites: frozenset[int] | None = None) -> dict[str, Any]:
    """Kennzahlen – bei eingeschränkter Sicht nur über die sichtbaren Standorte."""
    below_min, below_min_total = articles.list_articles(db, below_min=True, page_size=20, sites=sites)
    recent, _ = movements.list_movements(db, page_size=10, sites=sites)
    site_filter = [Site.id.in_(sites)] if sites is not None else []
    location_filter = [StorageLocation.site_id.in_(sites)] if sites is not None else []

    by_site = db.execute(
        select(
            Site.id,
            Site.code,
            Site.name,
            func.coalesce(func.sum(Stock.quantity), 0),
            func.count(func.distinct(Stock.article_id)),
        )
        .select_from(Site)
        .outerjoin(StorageLocation, StorageLocation.site_id == Site.id)
        .outerjoin(Stock, (Stock.storage_location_id == StorageLocation.id) & (Stock.quantity > 0))
        .where(Site.is_active.is_(True), *site_filter)
        .group_by(Site.id)
        .order_by(Site.code)
    ).all()

    by_category = db.execute(
        select(
            Category.id,
            Category.name,
            func.coalesce(func.sum(Stock.quantity), 0),
            func.count(func.distinct(Article.id)),
        )
        .select_from(Category)
        .outerjoin(Article, (Article.category_id == Category.id) & Article.is_active.is_(True))
        .outerjoin(
            Stock,
            (Stock.article_id == Article.id)
            & Stock.storage_location_id.in_(select(StorageLocation.id).where(*location_filter)),
        )
        .where(Category.is_active.is_(True))
        .group_by(Category.id)
        .order_by(Category.name)
    ).all()

    return {
        "article_count": db.scalar(select(func.count(Article.id)).where(Article.is_active.is_(True))) or 0,
        "below_min_count": below_min_total,
        "below_min": below_min,
        "recent_movements": recent,
        "stock_by_site": [
            {"site_id": r[0], "code": r[1], "name": r[2], "quantity": int(r[3]), "article_count": r[4]} for r in by_site
        ],
        "stock_by_category": [
            {"category_id": r[0], "name": r[1], "quantity": int(r[2]), "article_count": r[3]} for r in by_category
        ],
    }
