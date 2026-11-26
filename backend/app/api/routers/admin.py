"""Lager-Berechtigungen, zentrale Einstellungen und P-touch-Dateien."""

from urllib.parse import quote

from fastapi import APIRouter, status
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import AdminUser, AnyUser, AppSettings, DbSession
from app.api.schemas import (
    AccessRuleIn,
    AccessRuleOut,
    AppSettingsModel,
    KnownSubjectsOut,
    PtouchRequest,
)
from app.application import access, appsettings
from app.domain.enums import AccessLevel
from app.domain.errors import NotFoundError
from app.infrastructure.db.models import Article
from app.infrastructure.ptouch import lbx

router = APIRouter()

# --- Lager-Berechtigungen (nur Administratoren) -----------------------------------


@router.get("/access/rules", response_model=list[AccessRuleOut], tags=["Berechtigungen"], summary="Regeln je Standort")
def list_rules(db: DbSession, _: AdminUser) -> list[AccessRuleOut]:
    return [AccessRuleOut.from_model(rule) for rule in access.list_rules(db)]


@router.post(
    "/access/rules", response_model=AccessRuleOut, status_code=status.HTTP_201_CREATED, tags=["Berechtigungen"]
)
def create_rule(body: AccessRuleIn, db: DbSession, admin: AdminUser) -> AccessRuleOut:
    rule = access.create_rule(
        db,
        admin,
        subject_type=body.subject_type,
        subject=body.subject,
        label=body.label,
        site_id=body.site_id,
        level=AccessLevel.from_key(body.level),
    )
    return AccessRuleOut.from_model(rule)


@router.delete("/access/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Berechtigungen"])
def delete_rule(rule_id: int, db: DbSession, admin: AdminUser) -> None:
    access.delete_rule(db, admin, rule_id)


@router.get(
    "/access/subjects",
    response_model=KnownSubjectsOut,
    tags=["Berechtigungen"],
    summary="Bekannte Benutzer und Gruppen (aus bisherigen Anmeldungen) als Auswahlhilfe",
)
def known_subjects(db: DbSession, _: AdminUser) -> KnownSubjectsOut:
    return KnownSubjectsOut(**access.known_subjects(db))


# --- Zentrale Einstellungen ---------------------------------------------------------


@router.get("/settings", response_model=AppSettingsModel, tags=["Einstellungen"], summary="Einstellungen lesen")
def get_settings(db: DbSession, _: AnyUser) -> AppSettingsModel:
    return AppSettingsModel(**appsettings.load(db))


@router.put("/settings", response_model=AppSettingsModel, tags=["Einstellungen"], summary="Einstellungen ändern")
def put_settings(body: AppSettingsModel, db: DbSession, admin: AdminUser) -> AppSettingsModel:
    return AppSettingsModel(**appsettings.save(db, admin, body.model_dump()))


# --- P-touch -------------------------------------------------------------------------


@router.post(
    "/labels/ptouch",
    tags=["Etiketten"],
    summary="Etiketten als Datei für Brother P-touch Editor (.lbx oder Datenliste .csv)",
    response_class=Response,
)
def ptouch_labels(body: PtouchRequest, db: DbSession, _: AnyUser, settings: AppSettings) -> Response:
    stored = AppSettingsModel(**appsettings.load(db))
    base_url = (stored.label_base_url or body.base_url or f"https://{settings.server_name}").rstrip("/")

    articles = list(
        db.scalars(select(Article).where(Article.id.in_(body.article_ids)).order_by(Article.article_number))
    )
    if not articles:
        raise NotFoundError("Keine Artikel gefunden")
    labels = [
        lbx.LabelData(
            article_number=a.article_number,
            name=a.name,
            meta=" · ".join(
                part
                for part in (
                    f"{format(a.cable_length_m.normalize(), 'f').replace('.', ',')} m" if a.cable_length_m else "",
                    a.category.name,
                )
                if part
            ),
            qr_content=f"{base_url}/s/{quote(a.article_number, safe='')}",
        )
        for a in articles
    ]

    if body.format == "csv":
        content, filename = lbx.build_csv(labels), "lagerfuchs-ptouch-daten.csv"
        media = "text/csv; charset=windows-1252"
    elif len(labels) == 1:
        content = lbx.build_lbx(labels[0], stored.ptouch_tape_mm, stored.ptouch_printer)
        filename, media = f"{lbx.safe_name(labels[0].article_number)}.lbx", "application/octet-stream"
    else:
        content = lbx.build_lbx_archive(labels, stored.ptouch_tape_mm, stored.ptouch_printer)
        filename, media = "lagerfuchs-ptouch-etiketten.zip", "application/zip"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
