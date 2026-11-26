"""Audit-Trail: jede schreibende Aktion erzeugt einen Eintrag in derselben Transaktion
– und zusätzlich eine Logzeile, damit der Vorgang auch außerhalb der Datenbank belegt ist."""

import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from app.domain.entities import CurrentUser
from app.infrastructure.db.models import (
    AccessRule,
    Article,
    AuditLog,
    Category,
    Manufacturer,
    Site,
    StorageLocation,
)

# Eigener Logger: lässt sich im zentralen Logging gezielt herausfiltern
audit_logger = logging.getLogger("lagerfuchs.audit")
_log_enabled: ContextVar[bool] = ContextVar("audit_log_enabled", default=True)


@contextmanager
def silenced() -> Iterator[None]:
    """Unterdrückt die Logzeilen (nicht die Datenbankeinträge) – für Vorgänge, die erst am Ende
    feststehen, z. B. der Probelauf eines Imports, der wieder zurückgerollt wird."""
    token = _log_enabled.set(False)
    try:
        yield
    finally:
        _log_enabled.reset(token)


def record(
    db: Session,
    user: CurrentUser,
    action: str,
    entity_type: str,
    entity_id: int | str | None,
    changes: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            username=user.username,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            changes=jsonable_encoder(changes or {}),
        )
    )
    if not _log_enabled.get():
        return
    audit_logger.info(
        "audit",
        extra={
            "user": user.username,
            "action": action,
            "entity_type": entity_type,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "changes": jsonable_encoder(changes or {}),
        },
    )


def _conditions(
    *,
    entity_type: str | None = None,
    username: str | None = None,
    action: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
) -> list[Any]:
    conds: list[Any] = []
    if entity_type:
        conds.append(AuditLog.entity_type == entity_type)
    if username:
        conds.append(AuditLog.username == username.lower())
    if action:
        # "movement" fasst Wareneingang, Warenausgang und Umlagerung zusammen
        conds.append(
            AuditLog.action.startswith("movement_", autoescape=True)
            if action == "movement"
            else AuditLog.action == action
        )
    if date_from:
        conds.append(AuditLog.created_at >= datetime.combine(date_from, time.min).astimezone())
    if date_to:
        conds.append(AuditLog.created_at <= datetime.combine(date_to, time.max).astimezone())
    for term in (q or "").split()[:6]:
        # Freitext: in den Details (alte/neue Werte), der Objektnummer und dem Benutzernamen
        conds.append(
            or_(
                cast(AuditLog.changes, String).icontains(term, autoescape=True),
                AuditLog.entity_id.icontains(term, autoescape=True),
                AuditLog.username.icontains(term, autoescape=True),
                # … und alle Einträge zu Artikeln, deren Nummer oder Bezeichnung passt
                # (Buchungen nennen den Artikel nur über seine interne Nummer)
                and_(
                    AuditLog.entity_type == "article",
                    AuditLog.entity_id.in_(
                        select(cast(Article.id, String)).where(
                            or_(
                                Article.article_number.icontains(term, autoescape=True),
                                Article.name.icontains(term, autoescape=True),
                            )
                        )
                    ),
                ),
            )
        )
    return conds


def list_entries(db: Session, *, page: int, page_size: int, **filters: Any) -> tuple[list[AuditLog], int]:
    conds = _conditions(**filters)
    total = db.scalar(select(func.count(AuditLog.id)).where(*conds)) or 0
    items = db.scalars(
        select(AuditLog)
        .where(*conds)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


def facets(db: Session) -> dict[str, list[str]]:
    """Vorkommende Benutzer, Objekttypen und Aktionen – für die Auswahllisten der Filter."""
    return {
        "usernames": list(db.scalars(select(AuditLog.username).distinct().order_by(AuditLog.username))),
        "entity_types": list(db.scalars(select(AuditLog.entity_type).distinct().order_by(AuditLog.entity_type))),
        "actions": list(db.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action))),
    }


def entity_labels(db: Session, entries: Iterable[AuditLog]) -> dict[tuple[str, str], str]:
    """Lesbare Namen der betroffenen Objekte (Artikelnummer statt interner Nummer usw.).
    Gelöschte Objekte haben keinen Namen mehr – dort bleibt die Nummer stehen."""
    ids: dict[str, set[int]] = {}
    for entry in entries:
        if entry.entity_id and entry.entity_id.isdigit():
            ids.setdefault(entry.entity_type, set()).add(int(entry.entity_id))

    labels: dict[tuple[str, str], str] = {}

    def collect(entity_type: str, rows: Iterable[tuple[int, str]]) -> None:
        for row_id, label in rows:
            labels[(entity_type, str(row_id))] = label

    if ids.get("article"):
        rows = db.execute(
            select(Article.id, Article.article_number, Article.name).where(Article.id.in_(ids["article"]))
        )
        collect("article", ((i, f"{number} – {name}") for i, number, name in rows))
    if ids.get("site"):
        rows = db.execute(select(Site.id, Site.code, Site.name).where(Site.id.in_(ids["site"])))
        collect("site", ((i, f"{code} – {name}") for i, code, name in rows))
    if ids.get("storage_location"):
        for location in db.scalars(select(StorageLocation).where(StorageLocation.id.in_(ids["storage_location"]))):
            labels[("storage_location", str(location.id))] = location.label
    for entity_type, model in (("category", Category), ("manufacturer", Manufacturer)):
        if ids.get(entity_type):
            rows = db.execute(select(model.id, model.name).where(model.id.in_(ids[entity_type])))
            collect(entity_type, ((i, name) for i, name in rows))
    if ids.get("access_rule"):
        rows = db.execute(
            select(AccessRule.id, AccessRule.label, AccessRule.subject).where(AccessRule.id.in_(ids["access_rule"]))
        )
        collect("access_rule", ((i, label or subject) for i, label, subject in rows))
    return labels
