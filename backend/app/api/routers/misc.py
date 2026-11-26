"""Dashboard, Audit-Trail und Health Checks."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api.deps import AdminUser, AnyUser, DbSession, VisibleSites
from app.api.schemas import ArticleOut, AuditFacets, AuditOut, AuditPage, DashboardOut, HealthOut, MovementOut
from app.application import audit, dashboard

router = APIRouter()


@router.get("/dashboard", response_model=DashboardOut, tags=["Dashboard"], summary="Kennzahlen")
def get_dashboard(db: DbSession, _: AnyUser, sites: VisibleSites) -> DashboardOut:
    data = dashboard.get_dashboard(db, sites)
    data["below_min"] = [ArticleOut.from_model(a, t) for a, t in data["below_min"]]
    data["recent_movements"] = [MovementOut.from_model(m) for m in data["recent_movements"]]
    return DashboardOut(**data)


@router.get("/audit", response_model=AuditPage, tags=["Audit"], summary="Audit-Trail (nur Administratoren)")
def list_audit(
    db: DbSession,
    _: AdminUser,
    entity_type: str | None = None,
    username: str | None = None,
    action: Annotated[str | None, Query(description='Aktion; "movement" = alle Lagerbewegungen')] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: Annotated[str | None, Query(description="Freitext in Details, Objektnummer, Benutzer", max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditPage:
    items, total = audit.list_entries(
        db,
        entity_type=entity_type,
        username=username,
        action=action,
        date_from=date_from,
        date_to=date_to,
        q=q,
        page=page,
        page_size=page_size,
    )
    labels = audit.entity_labels(db, items)
    return AuditPage(
        items=[
            AuditOut.model_validate(i).model_copy(
                update={"entity_label": labels.get((i.entity_type, i.entity_id or ""))}
            )
            for i in items
        ],
        total=total,
    )


@router.get("/audit/facets", response_model=AuditFacets, tags=["Audit"], summary="Auswahlwerte für die Filter")
def audit_facets(db: DbSession, _: AdminUser) -> AuditFacets:
    return AuditFacets(**audit.facets(db))


@router.get("/health/live", response_model=HealthOut, tags=["Health"], summary="Prozess läuft")
def live() -> HealthOut:
    return HealthOut(status="ok", version=__version__)


@router.get("/health/ready", response_model=HealthOut, tags=["Health"], summary="Datenbank erreichbar")
def ready(db: DbSession) -> HealthOut:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Datenbank nicht erreichbar") from exc
    return HealthOut(status="ok", version=__version__)
