"""Stammdaten: Standorte, Lagerorte, Kategorien, Hersteller."""

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import AdminUser, AnyUser, DbSession, ManagerUser, VisibleSites
from app.api.schemas import (
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    ManufacturerIn,
    ManufacturerOut,
    SiteIn,
    SiteOut,
    SiteUpdate,
    StorageLocationIn,
    StorageLocationOut,
    StorageLocationUpdate,
)
from app.application import access, masterdata
from app.domain.enums import AccessLevel
from app.domain.errors import NotFoundError, RuleViolationError
from app.infrastructure.db.models import Category, Manufacturer, Site, StorageLocation

router = APIRouter(tags=["Stammdaten"])

# --- Standorte -------------------------------------------------------------------


@router.get("/sites", response_model=list[SiteOut], summary="Standorte")
def list_sites(db: DbSession, _: AnyUser, sites: VisibleSites, include_inactive: bool = False) -> list[SiteOut]:
    stmt = select(Site).order_by(Site.code)
    if sites is not None:
        stmt = stmt.where(Site.id.in_(sites))
    if not include_inactive:
        stmt = stmt.where(Site.is_active.is_(True))
    usage = masterdata.site_usage(db)
    return [
        SiteOut.model_validate(s).model_copy(
            update={"article_count": usage.get(s.id, (0, False))[0], "has_history": usage.get(s.id, (0, False))[1]}
        )
        for s in db.scalars(stmt)
    ]


@router.post("/sites", response_model=SiteOut, status_code=status.HTTP_201_CREATED)
def create_site(body: SiteIn, db: DbSession, user: AdminUser) -> Site:
    return masterdata.create(db, user, Site, "site", body.model_dump())


@router.patch("/sites/{site_id}", response_model=SiteOut)
def update_site(site_id: int, body: SiteUpdate, db: DbSession, user: AdminUser) -> Site:
    return masterdata.update(db, user, Site, "site", site_id, _without_none(body, keep={"address"}))


@router.delete(
    "/sites/{site_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Standort samt Lagerorten löschen (nur ohne Bestand und ohne Buchungen)",
)
def delete_site(site_id: int, db: DbSession, user: AdminUser) -> None:
    masterdata.delete_site(db, user, site_id)


# --- Lagerorte -------------------------------------------------------------------


@router.get("/storage-locations", response_model=list[StorageLocationOut], summary="Lagerorte")
def list_storage_locations(
    db: DbSession, _: AnyUser, sites: VisibleSites, site_id: int | None = None, include_inactive: bool = False
) -> list[StorageLocationOut]:
    stmt = select(StorageLocation).join(Site).order_by(Site.code, StorageLocation.name)
    if sites is not None:
        stmt = stmt.where(StorageLocation.site_id.in_(sites))
    if site_id:
        stmt = stmt.where(StorageLocation.site_id == site_id)
    if not include_inactive:
        stmt = stmt.where(StorageLocation.is_active.is_(True))
    usage = masterdata.location_usage(db)
    return [StorageLocationOut.from_model(loc, usage.get(loc.id, (0, False))) for loc in db.scalars(stmt)]


@router.post("/storage-locations", response_model=StorageLocationOut, status_code=status.HTTP_201_CREATED)
def create_storage_location(body: StorageLocationIn, db: DbSession, user: AnyUser) -> StorageLocationOut:
    if db.get(Site, body.site_id) is None:
        raise RuleViolationError("Standort existiert nicht")
    # Lagerorte verwaltet, wer am Standort die Stufe "administrativ" hat
    access.require(user, body.site_id, AccessLevel.ADMIN, "Lagerorte dieses Standorts verwalten")
    loc = masterdata.create(db, user, StorageLocation, "storage_location", body.model_dump())
    return StorageLocationOut.from_model(loc)


@router.patch("/storage-locations/{location_id}", response_model=StorageLocationOut)
def update_storage_location(
    location_id: int, body: StorageLocationUpdate, db: DbSession, user: AnyUser
) -> StorageLocationOut:
    existing = db.get(StorageLocation, location_id)
    if existing is None:
        raise NotFoundError("Eintrag nicht gefunden")
    access.require(user, existing.site_id, AccessLevel.ADMIN, "Lagerorte dieses Standorts verwalten")
    loc = masterdata.update(
        db, user, StorageLocation, "storage_location", location_id, _without_none(body, keep={"description"})
    )
    return StorageLocationOut.from_model(loc)


@router.delete(
    "/storage-locations/{location_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Lagerort löschen (nur ohne Bestand und ohne Buchungen)",
)
def delete_storage_location(location_id: int, db: DbSession, user: AnyUser) -> None:
    location = db.get(StorageLocation, location_id)
    if location is None:
        raise NotFoundError("Eintrag nicht gefunden")
    access.require(user, location.site_id, AccessLevel.ADMIN, "Lagerorte dieses Standorts verwalten")
    masterdata.delete_storage_location(db, user, location)


# --- Kategorien ------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut], summary="Kategorien")
def list_categories(db: DbSession, _: AnyUser, include_inactive: bool = False) -> list[CategoryOut]:
    stmt = select(Category).order_by(Category.name)
    if not include_inactive:
        stmt = stmt.where(Category.is_active.is_(True))
    counts = masterdata.article_counts(db)
    return [
        CategoryOut.model_validate(c).model_copy(update={"article_count": counts.get(c.id, 0)})
        for c in db.scalars(stmt)
    ]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, db: DbSession, user: ManagerUser) -> Category:
    return masterdata.create(db, user, Category, "category", body.model_dump())


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: int, body: CategoryUpdate, db: DbSession, user: ManagerUser) -> Category:
    return masterdata.update(db, user, Category, "category", category_id, _without_none(body, keep={"description"}))


@router.delete(
    "/categories/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Kategorie löschen (nur ohne Artikel, auch ohne deaktivierte)",
)
def delete_category(category_id: int, db: DbSession, user: ManagerUser) -> None:
    masterdata.delete_category(db, user, category_id)


# --- Hersteller ------------------------------------------------------------------


@router.get("/manufacturers", response_model=list[ManufacturerOut], summary="Hersteller")
def list_manufacturers(db: DbSession, _: AnyUser) -> list[Manufacturer]:
    return list(db.scalars(select(Manufacturer).order_by(Manufacturer.name)))


@router.post("/manufacturers", response_model=ManufacturerOut, status_code=status.HTTP_201_CREATED)
def create_manufacturer(body: ManufacturerIn, db: DbSession, user: ManagerUser) -> Manufacturer:
    return masterdata.create(db, user, Manufacturer, "manufacturer", body.model_dump())


@router.patch("/manufacturers/{manufacturer_id}", response_model=ManufacturerOut)
def update_manufacturer(manufacturer_id: int, body: ManufacturerIn, db: DbSession, user: ManagerUser) -> Manufacturer:
    return masterdata.update(db, user, Manufacturer, "manufacturer", manufacturer_id, body.model_dump())


def _without_none(body, keep: set[str]) -> dict:
    """Nur gesendete Felder übernehmen; Pflichtfelder können nicht auf null gesetzt werden."""
    data = body.model_dump(exclude_unset=True)
    return {k: v for k, v in data.items() if v is not None or k in keep}
