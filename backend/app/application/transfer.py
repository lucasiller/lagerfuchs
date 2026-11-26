"""CSV-Import und -Export.

Format: Semikolon-getrennt, UTF-8 (mit BOM, damit Excel Umlaute richtig anzeigt).
Der Import erkennt auch Komma- und Tabulator-getrennte Dateien.

Regeln des Imports
  - Schlüssel ist die Artikelnummer: unbekannt → Artikel wird angelegt, bekannt → geändert
    (nur Spalten, die in der Datei vorkommen und nicht leer sind).
  - Fehlende Kategorien und Hersteller werden angelegt.
  - Standort und Lagerort müssen existieren.
  - "Bestand" wird als Wareneingang gebucht – aber nur, wenn der Artikel an diesem Lagerort
    noch keinen Bestand hat (Erstbestand). Vorhandene Bestände werden nie überschrieben.
  - Alles oder nichts: Enthält die Datei Fehler, wird nichts gespeichert.
"""

import csv
import io
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import articles, audit, movements
from app.domain.entities import CurrentUser
from app.domain.enums import MovementType
from app.domain.errors import DomainError, RuleViolationError
from app.infrastructure.db.models import (
    Article,
    Category,
    Manufacturer,
    Site,
    Stock,
    StockMovement,
    StorageLocation,
)

DELIMITER = ";"
MAX_ROWS = 5000

# Spalten der Vorlage (Reihenfolge = Export "Artikel und Bestände")
COLUMNS = [
    ("Artikelnummer", "article_number"),
    ("Bezeichnung", "name"),
    ("Kategorie", "category"),
    ("Hersteller", "manufacturer"),
    ("Beschreibung", "description"),
    ("Seriennummer", "serial_number"),
    ("Kabellaenge_m", "cable_length_m"),
    ("Einheit", "unit"),
    ("Mindestbestand", "min_stock"),
    ("Bemerkungen", "notes"),
    ("Standort", "site"),
    ("Lagerort", "location"),
    ("Bestand", "stock"),
]


def _key(header: str) -> str:
    """Spaltenüberschrift tolerant vergleichen: Groß/Klein, Umlaute, Leer- und Sonderzeichen egal."""
    text = header.strip().lower()
    for src, dst in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(src, dst)
    return re.sub(r"[^a-z0-9]", "", text)


HEADER_MAP = {_key(label): field for label, field in COLUMNS} | {
    "kabellaenge": "cable_length_m",
    "laenge": "cable_length_m",
    "laengem": "cable_length_m",
    "name": "name",
    "nummer": "article_number",
    "artikelnr": "article_number",
    "bemerkung": "notes",
    "menge": "stock",
    "minbestand": "min_stock",
}

# --- Export ---------------------------------------------------------------------


def _cell(value: Any) -> str:
    """Schutz vor Formel-Injektion: Excel würde Zellen, die mit = + - @ beginnen, ausführen."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f").replace(".", ",")
    if isinstance(value, datetime):
        return value.astimezone().strftime("%d.%m.%Y %H:%M:%S")
    text = str(value)
    if isinstance(value, str) and text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=DELIMITER, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return "﻿" + buffer.getvalue()


def export_template() -> str:
    return _csv([label for label, _ in COLUMNS], [])


def export_articles(db: Session, sites: frozenset[int] | None = None) -> str:
    """Eine Zeile je Artikel und Lagerort (Artikel ohne Bestand: eine Zeile ohne Lagerort).
    Die Datei lässt sich unverändert wieder importieren."""
    stocks = db.execute(
        select(Stock.article_id, Site.code, StorageLocation.name, Stock.quantity)
        .join(StorageLocation, StorageLocation.id == Stock.storage_location_id)
        .join(Site, Site.id == StorageLocation.site_id)
        .where(Stock.quantity > 0, *([Site.id.in_(sites)] if sites is not None else []))
        .order_by(Site.code, StorageLocation.name)
    ).all()
    by_article: dict[int, list[tuple[str, str, int]]] = {}
    for article_id, site_code, location_name, quantity in stocks:
        by_article.setdefault(article_id, []).append((site_code, location_name, quantity))

    rows: list[list[Any]] = []
    for a in db.scalars(select(Article).where(Article.is_active.is_(True)).order_by(Article.article_number)):
        base = [
            a.article_number,
            a.name,
            a.category.name,
            a.manufacturer.name if a.manufacturer else "",
            a.description,
            a.serial_number,
            a.cable_length_m,
            a.unit,
            a.min_stock,
            a.notes,
        ]
        for site_code, location_name, quantity in by_article.get(a.id) or [("", "", "")]:
            rows.append([*base, site_code, location_name, quantity])
    return _csv([label for label, _ in COLUMNS], rows)


def export_movements(
    db: Session, date_from: date | None, date_to: date | None, sites: frozenset[int] | None = None
) -> str:
    conds = []
    if sites is not None:
        visible = select(StorageLocation.id).where(StorageLocation.site_id.in_(sites))
        conds.append(StockMovement.source_location_id.in_(visible) | StockMovement.target_location_id.in_(visible))
    if date_from:
        conds.append(StockMovement.created_at >= datetime.combine(date_from, time.min).astimezone())
    if date_to:
        conds.append(StockMovement.created_at <= datetime.combine(date_to, time.max).astimezone())
    labels = {"in": "Wareneingang", "out": "Warenausgang", "transfer": "Umlagerung"}
    rows = [
        [
            m.created_at,
            labels.get(m.type, m.type),
            m.article.article_number,
            m.article.name,
            m.quantity,
            m.article.unit,
            m.source_location.label if m.source_location else "",
            m.target_location.label if m.target_location else "",
            m.reference,
            m.note,
            m.username,
        ]
        for m in db.scalars(
            select(StockMovement).where(*conds).order_by(StockMovement.created_at, StockMovement.id).limit(100_000)
        )
    ]
    header = [
        "Zeitpunkt",
        "Art",
        "Artikelnummer",
        "Bezeichnung",
        "Menge",
        "Einheit",
        "Von",
        "Nach",
        "Referenz",
        "Bemerkung",
        "Benutzer",
    ]
    return _csv(header, rows)


# --- Import ---------------------------------------------------------------------


def _parse(content: str) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    text = content.lstrip("﻿")
    first_line = text.split("\n", 1)[0]
    delimiter = max((DELIMITER, ",", "\t"), key=first_line.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration as exc:
        raise RuleViolationError("Die Datei ist leer") from exc

    fields = [HEADER_MAP.get(_key(h)) for h in header]
    unknown = [h for h, f in zip(header, fields, strict=True) if f is None and h.strip()]
    if "article_number" not in fields:
        raise RuleViolationError("Die Spalte „Artikelnummer“ fehlt")
    if unknown:
        raise RuleViolationError(f"Unbekannte Spalten: {', '.join(unknown)}")

    rows = []
    for line_no, raw in enumerate(reader, start=2):
        if not any(cell.strip() for cell in raw):
            continue
        row = {f: (raw[i].strip() if i < len(raw) else "") for i, f in enumerate(fields) if f}
        rows.append((line_no, row))
        if len(rows) > MAX_ROWS:
            raise RuleViolationError(f"Zu viele Zeilen (maximal {MAX_ROWS} je Import)")
    return [f for f in fields if f], rows


def _number(value: str, label: str) -> Decimal:
    try:
        number = Decimal(value.replace(" ", "").replace(",", "."))
    except InvalidOperation as exc:
        raise RuleViolationError(f"{label}: „{value}“ ist keine Zahl") from exc
    if number < 0:
        raise RuleViolationError(f"{label} darf nicht negativ sein")
    return number


def _integer(value: str, label: str) -> int:
    number = _number(value, label)
    if number != number.to_integral_value():
        raise RuleViolationError(f"{label}: „{value}“ ist keine ganze Zahl")
    return int(number)


def _by_name(db: Session, model: Any, name: str) -> Any | None:
    return db.scalar(select(model).where(func.lower(model.name) == name.lower()))


def import_articles(db: Session, user: CurrentUser, content: str, *, dry_run: bool) -> dict[str, Any]:
    _fields, rows = _parse(content)
    report: dict[str, Any] = {
        "dry_run": dry_run,
        "committed": False,
        "rows": len(rows),
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "stock_booked": 0,
        "new_categories": [],
        "new_manufacturers": [],
        "errors": [],
        "warnings": [],
    }

    def note(kind: str, line: int, number: str | None, message: str) -> None:
        report[kind].append({"line": line, "article_number": number or None, "message": message})

    # Logzeilen erst nach erfolgreichem Abschluss – ein Probelauf wird ja zurückgerollt
    with audit.silenced():
        for line, row in rows:
            number = row.get("article_number", "")
            try:
                # Jede Zeile in einem Savepoint: ein Fehler macht nur diese Zeile rückgängig
                with db.begin_nested():
                    _import_row(
                        db, user, row, report, lambda msg, line=line, number=number: note("warnings", line, number, msg)
                    )
            except DomainError as exc:
                note("errors", line, number, exc.message)

        if dry_run or report["errors"]:
            db.rollback()
        else:
            audit.record(
                db,
                user,
                "import",
                "article",
                None,
                {
                    k: report[k]
                    for k in ("rows", "created", "updated", "stock_booked", "new_categories", "new_manufacturers")
                },
            )
            db.commit()
            report["committed"] = True
    if report["committed"]:
        audit.audit_logger.info(
            "audit",
            extra={
                "user": user.username,
                "action": "import",
                "entity_type": "article",
                "entity_id": None,
                "changes": {k: report[k] for k in ("rows", "created", "updated", "stock_booked")},
            },
        )
    return report


def _import_row(db: Session, user: CurrentUser, row: dict[str, str], report: dict[str, Any], warn: Any) -> None:
    number = row.get("article_number", "")
    if not number:
        raise RuleViolationError("Artikelnummer fehlt")
    if len(number) > 64:
        raise RuleViolationError("Artikelnummer ist länger als 64 Zeichen")

    data: dict[str, Any] = {}
    for field in ("name", "description", "serial_number", "unit", "notes"):
        if row.get(field):
            data[field] = row[field]
    if row.get("cable_length_m"):
        data["cable_length_m"] = _number(row["cable_length_m"], "Kabellänge").quantize(Decimal("0.01"))
    if row.get("min_stock"):
        data["min_stock"] = _integer(row["min_stock"], "Mindestbestand")

    if row.get("category"):
        category = _by_name(db, Category, row["category"])
        if category is None:
            category = Category(name=row["category"])
            db.add(category)
            db.flush()
            audit.record(db, user, "create", "category", category.id, {"new": {"name": category.name}, "via": "import"})
            report["new_categories"].append(category.name)
        data["category_id"] = category.id
    if row.get("manufacturer"):
        manufacturer = _by_name(db, Manufacturer, row["manufacturer"])
        if manufacturer is None:
            manufacturer = Manufacturer(name=row["manufacturer"])
            db.add(manufacturer)
            db.flush()
            audit.record(
                db,
                user,
                "create",
                "manufacturer",
                manufacturer.id,
                {"new": {"name": manufacturer.name}, "via": "import"},
            )
            report["new_manufacturers"].append(manufacturer.name)
        data["manufacturer_id"] = manufacturer.id

    article = db.scalar(select(Article).where(func.lower(Article.article_number) == number.lower()))
    if article is None:
        if "name" not in data:
            raise RuleViolationError("Bezeichnung fehlt (neuer Artikel)")
        if "category_id" not in data:
            raise RuleViolationError("Kategorie fehlt (neuer Artikel)")
        article = articles.create_article(db, user, {"article_number": number, **data}, commit=False)
        report["created"] += 1
    else:
        _article, changed = articles.update_article(db, user, article.id, data, commit=False)
        report["updated" if changed else "unchanged"] += 1

    # Erstbestand
    stock_text = row.get("stock", "")
    quantity = _integer(stock_text, "Bestand") if stock_text else 0
    site_name, location_name = row.get("site", ""), row.get("location", "")
    if quantity > 0:
        if not site_name or not location_name:
            raise RuleViolationError("Für einen Bestand müssen Standort und Lagerort angegeben sein")
        site = db.scalar(
            select(Site).where(
                (func.lower(Site.code) == site_name.lower()) | (func.lower(Site.name) == site_name.lower())
            )
        )
        if site is None:
            raise RuleViolationError(f"Standort „{site_name}“ existiert nicht")
        location = db.scalar(
            select(StorageLocation).where(
                StorageLocation.site_id == site.id, func.lower(StorageLocation.name) == location_name.lower()
            )
        )
        if location is None:
            raise RuleViolationError(f"Lagerort „{location_name}“ existiert am Standort {site.code} nicht")
        existing = db.scalar(
            select(Stock.quantity).where(Stock.article_id == article.id, Stock.storage_location_id == location.id)
        )
        if existing:
            if existing != quantity:
                warn(
                    f"Bestand nicht geändert: an {site.code} / {location.name} "
                    f"liegen bereits {existing} (Datei: {quantity})"
                )
        else:
            movements.apply_movement(
                db,
                user,
                movement_type=MovementType.IN,
                article=article,
                quantity=quantity,
                source_location_id=None,
                target_location_id=location.id,
                reference="Import",
                note=None,
            )
            report["stock_booked"] += 1
