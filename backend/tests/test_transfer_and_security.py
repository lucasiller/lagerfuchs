"""CSV-Import/-Export und die Rechte des eingeschränkten Datenbankbenutzers."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app import dbsetup
from app.core.config import get_settings


def _import(client: TestClient, content: str, dry_run: bool) -> dict:
    response = client.post("/api/v1/import/articles", json={"content": content, "dry_run": dry_run})
    assert response.status_code == 200, response.text
    return response.json()


def test_import_dry_run_then_commit(manager: TestClient, stockroom):
    site, loc = stockroom["site"]["code"], stockroom["a"]["name"]
    csv = (
        "﻿Artikelnummer;Bezeichnung;Kategorie;Hersteller;Kabellaenge_m;Mindestbestand;Standort;Lagerort;Bestand\r\n"
        f"IMP-{site}-1;LWL-Kabel 2,5 m;Importkategorie {site};Importfirma {site};2,5;4;{site};{loc};12\r\n"
        f"IMP-{site}-2;Kabelbinder;Zubehör;;;;;;\r\n"
        "\r\n"
    )
    preview = _import(manager, csv, dry_run=True)
    assert preview["committed"] is False and preview["errors"] == []
    assert (preview["rows"], preview["created"], preview["stock_booked"]) == (2, 2, 1)
    assert preview["new_categories"] == [f"Importkategorie {site}"]
    # Probelauf hat nichts gespeichert
    assert manager.get("/api/v1/articles", params={"q": f"IMP-{site}-1"}).json()["total"] == 0

    result = _import(manager, csv, dry_run=False)
    assert result["committed"] is True and result["created"] == 2
    article = manager.get("/api/v1/articles", params={"q": f"IMP-{site}-1"}).json()["items"][0]
    assert (article["total_stock"], article["cable_length_m"], article["min_stock"]) == (12, 2.5, 4)
    assert article["manufacturer_name"] == f"Importfirma {site}"

    # Zweiter Import derselben Datei: nichts doppelt, Bestand bleibt
    again = _import(manager, csv, dry_run=False)
    assert (again["created"], again["updated"], again["unchanged"], again["stock_booked"]) == (0, 0, 2, 0)
    assert manager.get(f"/api/v1/articles/{article['id']}").json()["total_stock"] == 12


def test_import_with_errors_saves_nothing(manager: TestClient, stockroom):
    site = stockroom["site"]["code"]
    csv = (
        "Artikelnummer,Bezeichnung,Kategorie,Standort,Lagerort,Bestand\n"
        f"ERR-{site}-1,Gültig,Zubehör,,,\n"
        f"ERR-{site}-2,,Zubehör,,,\n"  # Bezeichnung fehlt
        f"ERR-{site}-3,Falscher Ort,Zubehör,{site},Gibt es nicht,5\n"
        f"ERR-{site}-4,Keine Zahl,Zubehör,{site},Schrank A,viele\n"
    )
    report = _import(manager, csv, dry_run=False)
    assert report["committed"] is False
    assert [e["line"] for e in report["errors"]] == [3, 4, 5]
    assert manager.get("/api/v1/articles", params={"q": f"ERR-{site}"}).json()["total"] == 0


def test_import_never_overwrites_existing_stock(manager: TestClient, stockroom):
    article, site, loc = stockroom["article"], stockroom["site"]["code"], stockroom["a"]["name"]
    csv = f"Artikelnummer;Mindestbestand;Standort;Lagerort;Bestand\n{article['article_number']};9;{site};{loc};99\n"
    report = _import(manager, csv, dry_run=False)
    assert report["committed"] is True and report["updated"] == 1 and report["stock_booked"] == 0
    assert "nicht geändert" in report["warnings"][0]["message"]
    detail = manager.get(f"/api/v1/articles/{article['id']}").json()
    assert (detail["total_stock"], detail["min_stock"]) == (10, 9)


def test_import_rejects_unknown_columns_and_readers(manager: TestClient, reader: TestClient):
    bad = manager.post("/api/v1/import/articles", json={"content": "Artikelnummer;Farbe\nA;rot\n", "dry_run": True})
    assert bad.status_code == 422 and "Farbe" in bad.json()["detail"]
    assert (
        reader.post("/api/v1/import/articles", json={"content": "Artikelnummer\nA\n", "dry_run": True}).status_code
        == 403
    )


def test_export_round_trips_and_neutralises_formulas(manager: TestClient, reader: TestClient, stockroom):
    manager.patch(f"/api/v1/articles/{stockroom['article']['id']}", json={"notes": '=HYPERLINK("http://x")'})
    export = reader.get("/api/v1/export/articles.csv")
    assert export.status_code == 200 and export.headers["content-type"].startswith("text/csv")
    assert "attachment" in export.headers["content-disposition"]
    text_ = export.content.decode("utf-8-sig")
    line = next(row for row in text_.splitlines() if row.startswith(stockroom["article"]["article_number"] + ";"))
    assert "'=HYPERLINK" in line and ";=HYPERLINK" not in line  # Formel entschärft
    assert line.endswith(f"{stockroom['site']['code']};Schrank A;10")
    # Export lässt sich unverändert wieder einlesen
    assert _import(manager, export.text, dry_run=True)["errors"] == []
    assert "Wareneingang" in reader.get("/api/v1/export/movements.csv").text
    assert reader.get("/api/v1/export/template.csv").text.lstrip("﻿").startswith("Artikelnummer;Bezeichnung")


def test_app_database_user_cannot_change_schema_or_history(stockroom, monkeypatch):
    """Der eingeschränkte Benutzer darf buchen, aber weder Historie ändern noch das Schema anfassen."""
    settings = get_settings().model_copy(
        update={"db_app_user": "lagerfuchs_app_test", "db_app_password": "nur-fuer-den-test"}
    )
    monkeypatch.setattr(dbsetup, "get_settings", lambda: settings)
    assert dbsetup.main() == 0
    assert dbsetup.main() == 0  # wiederholbar

    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM audit_log")) > 0
            conn.execute(text("UPDATE articles SET notes = notes WHERE id = :id"), {"id": stockroom["article"]["id"]})
            conn.rollback()
            for forbidden in (
                "DELETE FROM audit_log",
                "UPDATE stock_movements SET quantity = 1",
                "TRUNCATE audit_log",
                "DROP TABLE articles",
                "ALTER TABLE articles ADD COLUMN x int",
                "CREATE TABLE evil (id int)",
                "DROP TRIGGER audit_log_immutable ON audit_log",
                "UPDATE alembic_version SET version_num = 'x'",
            ):
                with pytest.raises(DBAPIError, match="permission denied|must be owner"):
                    conn.execute(text(forbidden))
                conn.rollback()
    finally:
        engine.dispose()
