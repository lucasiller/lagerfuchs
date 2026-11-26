"""Lager-Berechtigungen je Standort, zentrale Einstellungen und P-touch-Dateien."""

import io
import zipfile
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from tests.conftest import GROUPS

LAGER_GROUP = "cn=lagerfuchs-lagerverwalter," + GROUPS


def _rule(admin: TestClient, **body) -> dict:
    response = admin.post("/api/v1/access/rules", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def two_sites(admin: TestClient, manager: TestClient, stockroom) -> dict:
    """Zweiter Standort mit eigenem Bestand desselben Artikels."""
    code = stockroom["site"]["code"] + "B"
    site = admin.post("/api/v1/sites", json={"code": code, "name": "Zweiter Standort"}).json()
    loc = admin.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": "Regal"}).json()
    booked = manager.post(
        "/api/v1/movements",
        json={"type": "in", "article_id": stockroom["article"]["id"], "quantity": 7, "target_location_id": loc["id"]},
    )
    assert booked.status_code == 201
    yield {**stockroom, "site2": site, "loc2": loc}
    # Regeln dieses Tests wieder entfernen, damit andere Tests die Grundrolle sehen
    for rule in admin.get("/api/v1/access/rules").json():
        admin.delete(f"/api/v1/access/rules/{rule['id']}")


def test_without_rules_the_directory_role_applies_everywhere(manager: TestClient, reader: TestClient, two_sites):
    me = manager.get("/api/v1/auth/me").json()
    assert me["role"] == "manager" and me["access"] == {"global_admin": False, "default_level": "write", "sites": {}}
    assert reader.get("/api/v1/auth/me").json()["access"]["default_level"] == "read"
    assert manager.get(f"/api/v1/articles/{two_sites['article']['id']}").json()["total_stock"] == 17


def test_site_rules_restrict_booking_and_visibility(admin: TestClient, manager: TestClient, two_sites):
    article_id, site, site2 = two_sites["article"]["id"], two_sites["site"], two_sites["site2"]
    # lager: ändernd an Standort 1, nur lesend an Standort 2 – und sonst nirgends
    _rule(admin, subject_type="user", subject="LAGER", site_id=site["id"], level="write")
    _rule(admin, subject_type="user", subject="lager", site_id=site2["id"], level="read")

    me = manager.get("/api/v1/auth/me").json()
    assert me["access"]["default_level"] == "none"
    assert me["access"]["sites"] == {str(site["id"]): "write", str(site2["id"]): "read"}

    def book(**body) -> int:
        return manager.post("/api/v1/movements", json={"article_id": article_id, "quantity": 1, **body}).status_code

    assert book(type="out", source_location_id=two_sites["a"]["id"]) == 201
    assert book(type="out", source_location_id=two_sites["loc2"]["id"]) == 403  # nur lesend
    assert (
        book(type="transfer", source_location_id=two_sites["a"]["id"], target_location_id=two_sites["loc2"]["id"])
        == 403
    )
    assert book(type="in", target_location_id=two_sites["loc2"]["id"]) == 403

    visible = {s["id"] for s in manager.get("/api/v1/sites").json()}
    assert visible == {site["id"], site2["id"]}  # andere Standorte des Systems sind unsichtbar
    assert {loc["site_id"] for loc in manager.get("/api/v1/storage-locations").json()} == visible


def test_no_access_hides_stock_movements_and_dashboard(admin: TestClient, manager: TestClient, two_sites):
    article_id, site, site2 = two_sites["article"]["id"], two_sites["site"], two_sites["site2"]
    _rule(admin, subject_type="user", subject="lager", site_id=site["id"], level="write")  # Standort 2: nichts

    detail = manager.get(f"/api/v1/articles/{article_id}").json()
    assert detail["total_stock"] == 10 and {s["site_id"] for s in detail["stocks"]} == {site["id"]}
    listed = manager.get("/api/v1/articles", params={"q": two_sites["article"]["article_number"]}).json()["items"][0]
    assert listed["total_stock"] == 10
    assert manager.get("/api/v1/articles", params={"site_id": site2["id"]}).json()["total"] == 0

    history = manager.get("/api/v1/movements", params={"article_id": article_id}).json()["items"]
    assert all(site2["code"] not in f"{m['source']} {m['target']}" for m in history)
    assert [s["site_id"] for s in manager.get("/api/v1/dashboard").json()["stock_by_site"]] == [site["id"]]
    export = manager.get("/api/v1/export/articles.csv").text
    assert f";{site['code']};" in export and f";{site2['code']};" not in export
    # Der Administrator sieht weiterhin alles
    assert admin.get(f"/api/v1/articles/{article_id}").json()["total_stock"] == 17


def test_group_rules_all_sites_rule_and_personal_override(admin: TestClient, manager: TestClient, two_sites):
    site, site2 = two_sites["site"], two_sites["site2"]
    _rule(
        admin, subject_type="group", subject=LAGER_GROUP.upper(), site_id=None, level="read"
    )  # Gruppe: überall lesend
    _rule(
        admin, subject_type="group", subject=LAGER_GROUP, site_id=site["id"], level="admin"
    )  # … Standort 1 administrativ
    access = manager.get("/api/v1/auth/me").json()["access"]
    assert access["default_level"] == "read" and access["sites"] == {str(site["id"]): "admin"}
    assert manager.get("/api/v1/auth/me").json()["role"] == "manager"

    # Stufe "administrativ" am Standort: Lagerorte dort verwalten, aber nicht woanders
    assert manager.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": "Neu"}).status_code == 201
    assert manager.post("/api/v1/storage-locations", json={"site_id": site2["id"], "name": "Neu"}).status_code == 403
    assert manager.post("/api/v1/sites", json={"code": "NEIN", "name": "x"}).status_code == 403  # nur globale Admins

    # Eine persönliche Regel geht der Gruppenregel vor – auch nach unten
    _rule(admin, subject_type="user", subject="lager", site_id=site["id"], level="none")
    access = manager.get("/api/v1/auth/me").json()["access"]
    assert access["sites"] == {str(site["id"]): "none"}
    assert site["id"] not in {s["id"] for s in manager.get("/api/v1/sites").json()}


def test_rule_can_raise_a_reader_and_takes_effect_immediately(admin: TestClient, reader: TestClient, two_sites):
    article_id, a = two_sites["article"]["id"], two_sites["a"]["id"]
    body = {"type": "out", "article_id": article_id, "quantity": 1, "source_location_id": a}
    assert reader.post("/api/v1/movements", json=body).status_code == 403
    rule = _rule(admin, subject_type="user", subject="leser", site_id=two_sites["site"]["id"], level="write")
    assert reader.post("/api/v1/movements", json=body).status_code == 201  # ohne neue Anmeldung
    assert reader.get("/api/v1/auth/me").json()["role"] == "manager"
    admin.delete(f"/api/v1/access/rules/{rule['id']}")
    assert reader.post("/api/v1/movements", json=body).status_code == 403


def test_rules_are_admin_only_unique_and_audited(admin: TestClient, manager: TestClient, two_sites):
    body = {"subject_type": "user", "subject": "lager", "site_id": two_sites["site"]["id"], "level": "read"}
    assert manager.post("/api/v1/access/rules", json=body).status_code == 403
    assert manager.get("/api/v1/access/rules").status_code == 403
    rule = _rule(admin, **body)
    assert rule["site_code"] == two_sites["site"]["code"] and rule["created_by"] == "admin"
    assert admin.post("/api/v1/access/rules", json=body).status_code == 409
    assert admin.post("/api/v1/access/rules", json={**body, "site_id": 999_999}).status_code == 422
    subjects = admin.get("/api/v1/access/subjects").json()
    assert any(u["subject"] == "lager" for u in subjects["users"])
    assert any(g["subject"] == LAGER_GROUP for g in subjects["groups"])
    entries = admin.get("/api/v1/audit", params={"entity_type": "access_rule"}).json()["items"]
    assert entries[0]["action"] == "create" and entries[0]["username"] == "admin"


def test_central_settings(admin: TestClient, reader: TestClient):
    assert reader.get("/api/v1/settings").json()["ptouch_tape_mm"] in (12, 18, 24, 36)
    new = {
        "label_base_url": "https://lagerfuchs.example.org",
        "label_format": "roll-62x29",
        "ptouch_tape_mm": 18,
        "ptouch_printer": "Brother PT-P950NW",
    }
    assert reader.put("/api/v1/settings", json=new).status_code == 403
    assert admin.put("/api/v1/settings", json=new).json() == new
    assert reader.get("/api/v1/settings").json() == new
    assert admin.put("/api/v1/settings", json={**new, "ptouch_tape_mm": 13}).status_code == 422


def test_ptouch_files(admin: TestClient, reader: TestClient, two_sites):
    admin.put(
        "/api/v1/settings",
        json={
            "label_base_url": "https://lagerfuchs.example.org/",
            "label_format": "a4-3x8",
            "ptouch_tape_mm": 24,
            "ptouch_printer": "",
        },
    )
    article = two_sites["article"]
    single = reader.post("/api/v1/labels/ptouch", json={"article_ids": [article["id"]], "format": "lbx"})
    assert single.status_code == 200 and single.headers["content-disposition"].endswith('.lbx"')
    archive = zipfile.ZipFile(io.BytesIO(single.content))
    assert set(archive.namelist()) == {"label.xml", "prop.xml"}
    label = archive.read("label.xml").decode("utf-8")
    ElementTree.fromstring(label)  # wohlgeformtes XML
    ElementTree.fromstring(archive.read("prop.xml"))
    assert f"https://lagerfuchs.example.org/s/{article['article_number']}" in label
    assert 'protocol="QRCODE"' in label and article["name"] in label and 'format="261"' in label

    second = admin.post(
        "/api/v1/articles",
        json={
            "article_number": article["article_number"] + "-Ä&<",
            "name": "Sonder <Zeichen> & mehr",
            "category_id": two_sites["category"]["id"],
        },
    ).json()
    many = reader.post("/api/v1/labels/ptouch", json={"article_ids": [article["id"], second["id"]], "format": "lbx"})
    names = zipfile.ZipFile(io.BytesIO(many.content)).namelist()
    assert len(names) == 2 and all(n.endswith(".lbx") for n in names)
    inner = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(io.BytesIO(many.content)).read(names[1])))
    ElementTree.fromstring(inner.read("label.xml"))  # Sonderzeichen korrekt maskiert

    listing = reader.post("/api/v1/labels/ptouch", json={"article_ids": [article["id"], second["id"]], "format": "csv"})
    lines = listing.content.decode("cp1252").splitlines()
    assert lines[0] == "Artikelnummer;Bezeichnung;Zusatz;QR_Inhalt" and len(lines) == 3
    assert reader.post("/api/v1/labels/ptouch", json={"article_ids": [999_999_999], "format": "lbx"}).status_code == 404
