"""CSV-Import und -Export."""

from datetime import date

from fastapi import APIRouter
from fastapi.responses import Response

from app.api.deps import AnyUser, DbSession, ManagerUser, VisibleSites
from app.api.schemas import ImportReport, ImportRequest
from app.application import transfer

router = APIRouter(tags=["Import und Export"])


def _download(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/export/template.csv", summary="Leere Importvorlage", response_class=Response)
def export_template(_: AnyUser) -> Response:
    return _download(transfer.export_template(), "lagerfuchs-importvorlage.csv")


@router.get("/export/articles.csv", summary="Artikel mit Beständen je Lagerort", response_class=Response)
def export_articles(db: DbSession, _: AnyUser, sites: VisibleSites) -> Response:
    return _download(transfer.export_articles(db, sites), f"lagerfuchs-artikel-{date.today():%Y%m%d}.csv")


@router.get("/export/movements.csv", summary="Lagerbewegungen", response_class=Response)
def export_movements(
    db: DbSession, _: AnyUser, sites: VisibleSites, date_from: date | None = None, date_to: date | None = None
) -> Response:
    return _download(
        transfer.export_movements(db, date_from, date_to, sites), f"lagerfuchs-bewegungen-{date.today():%Y%m%d}.csv"
    )


@router.post(
    "/import/articles",
    response_model=ImportReport,
    summary="Artikel und Erstbestände aus CSV importieren (Probelauf mit dry_run=true)",
)
def import_articles(body: ImportRequest, db: DbSession, user: ManagerUser) -> ImportReport:
    return ImportReport(**transfer.import_articles(db, user, body.content, dry_run=body.dry_run))
