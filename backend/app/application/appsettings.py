"""Zentrale Einstellungen der Anwendung (Tabelle app_settings)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import audit
from app.domain.entities import CurrentUser
from app.infrastructure.db.models import AppSetting


def load(db: Session) -> dict[str, Any]:
    """Gespeicherte Werte; fehlende Schlüssel ergänzt das Schema mit seinen Standardwerten."""
    return {row.key: row.value for row in db.scalars(select(AppSetting))}


def save(db: Session, admin: CurrentUser, values: dict[str, Any]) -> dict[str, Any]:
    current = load(db)
    changes = {k: {"old": current.get(k), "new": v} for k, v in values.items() if current.get(k) != v}
    for key, change in changes.items():
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=change["new"]))
        else:
            row.value = change["new"]
    if changes:
        audit.record(db, admin, "update", "settings", None, changes)
        db.commit()
    return load(db)
