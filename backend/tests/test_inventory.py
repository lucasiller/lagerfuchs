"""Buchungslogik, Löschregeln und Unveränderlichkeit der Historie – gegen PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import login_as


def _stock(client: TestClient, article_id: int) -> dict[str, int]:
    detail = client.get(f"/api/v1/articles/{article_id}").json()
    return {s["storage_location_name"]: s["quantity"] for s in detail["stocks"]}


def _book(client: TestClient, **body) -> tuple[int, dict]:
    response = client.post("/api/v1/movements", json=body)
    return response.status_code, response.json()


def test_initial_stock_is_booked_as_goods_receipt(manager: TestClient, stockroom):
    article = stockroom["article"]
    assert article["total_stock"] == 10 and article["below_min"] is False
    history = manager.get(f"/api/v1/movements?article_id={article['id']}").json()["items"]
    assert [(m["type"], m["quantity"], m["reference"]) for m in history] == [("in", 10, "Anfangsbestand")]


def test_withdraw_transfer_and_receipt(manager: TestClient, stockroom):
    article_id, a, b = stockroom["article"]["id"], stockroom["a"]["id"], stockroom["b"]["id"]
    assert _book(manager, type="out", article_id=article_id, quantity=3, source_location_id=a)[0] == 201
    assert (
        _book(manager, type="transfer", article_id=article_id, quantity=4, source_location_id=a, target_location_id=b)[
            0
        ]
        == 201
    )
    assert _book(manager, type="in", article_id=article_id, quantity=2, target_location_id=b)[0] == 201
    assert _stock(manager, article_id) == {"Schrank A": 3, "Schrank B": 6}
    # 9 Stück bei Mindestbestand 5 → nicht unterschritten; nach weiterer Entnahme schon
    _book(manager, type="out", article_id=article_id, quantity=6, source_location_id=b)
    assert manager.get(f"/api/v1/articles/{article_id}").json()["below_min"] is True


def test_cannot_withdraw_more_than_available(manager: TestClient, stockroom):
    article_id, a = stockroom["article"]["id"], stockroom["a"]["id"]
    status, body = _book(manager, type="out", article_id=article_id, quantity=11, source_location_id=a)
    assert status == 409 and "reicht nicht aus" in body["detail"]
    assert _stock(manager, article_id) == {"Schrank A": 10}


@pytest.mark.parametrize(
    "body",
    [
        {"type": "out", "quantity": 1},  # Quelle fehlt
        {"type": "in", "quantity": 1},  # Ziel fehlt
        {"type": "transfer", "quantity": 1, "source_location_id": "a", "target_location_id": "a"},  # gleich
        {"type": "out", "quantity": 0, "source_location_id": "a"},  # Menge 0
    ],
)
def test_invalid_bookings_are_rejected(manager: TestClient, stockroom, body):
    body = {k: (stockroom[v]["id"] if v in ("a", "b") else v) for k, v in body.items()}
    status, _ = _book(manager, article_id=stockroom["article"]["id"], **body)
    assert status == 422
    assert _stock(manager, stockroom["article"]["id"]) == {"Schrank A": 10}


def test_parallel_withdrawals_never_oversell(stockroom):
    """20 gleichzeitige Entnahmen von je 1 Stück bei Bestand 10: genau 10 gelingen."""
    article_id, a = stockroom["article"]["id"], stockroom["a"]["id"]
    clients = [login_as("lager") for _ in range(4)]

    def withdraw(i: int) -> int:
        return _book(clients[i % 4], type="out", article_id=article_id, quantity=1, source_location_id=a)[0]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(withdraw, range(20)))
    assert results.count(201) == 10 and results.count(409) == 10
    assert clients[0].get(f"/api/v1/articles/{article_id}").json()["total_stock"] == 0


def test_inactive_article_cannot_be_booked(manager: TestClient, stockroom):
    article_id, a = stockroom["article"]["id"], stockroom["a"]["id"]
    manager.patch(f"/api/v1/articles/{article_id}", json={"is_active": False})
    assert _book(manager, type="out", article_id=article_id, quantity=1, source_location_id=a)[0] == 422


def test_delete_rules(admin: TestClient, manager: TestClient, stockroom):
    article_id = stockroom["article"]["id"]
    assert manager.delete(f"/api/v1/articles/{article_id}").status_code == 403  # nur Administratoren
    assert admin.delete(f"/api/v1/articles/{article_id}").status_code == 409  # hat Bestand und Historie
    fresh = manager.post(
        "/api/v1/articles",
        json={
            "article_number": f"DEL-{article_id}",
            "name": "ohne Historie",
            "category_id": stockroom["category"]["id"],
        },
    ).json()
    assert admin.delete(f"/api/v1/articles/{fresh['id']}").status_code == 204


def test_duplicate_article_number_is_rejected_case_insensitively(manager: TestClient, stockroom):
    response = manager.post(
        "/api/v1/articles",
        json={
            "article_number": stockroom["article"]["article_number"].lower(),
            "name": "Dublette",
            "category_id": stockroom["category"]["id"],
        },
    )
    assert response.status_code == 409


def test_search_finds_by_number_name_and_prefix(reader: TestClient, stockroom):
    number = stockroom["article"]["article_number"]
    for query in (number, number.lower(), "Testartikel", "testart"):
        items = reader.get("/api/v1/articles", params={"q": query, "page_size": 500}).json()["items"]
        assert any(a["article_number"] == number for a in items), query


def test_every_change_is_audited_with_user(admin: TestClient, manager: TestClient, stockroom):
    article_id = stockroom["article"]["id"]
    manager.patch(f"/api/v1/articles/{article_id}", json={"min_stock": 7})
    entries = admin.get("/api/v1/audit", params={"entity_type": "article", "page_size": 200}).json()["items"]
    mine = [e for e in entries if e["entity_id"] == str(article_id)]
    assert {e["action"] for e in mine} >= {"create", "movement_in", "update"}
    update_entry = next(e for e in mine if e["action"] == "update")
    assert update_entry["username"] == "lager" and update_entry["changes"]["min_stock"] == {"old": 5, "new": 7}


@pytest.mark.parametrize("table", ["audit_log", "stock_movements"])
@pytest.mark.parametrize("statement", ["UPDATE {t} SET username = 'x'", "DELETE FROM {t}", "TRUNCATE {t}"])
def test_history_tables_cannot_be_changed_even_by_the_database_owner(db, stockroom, table, statement):
    """Der Trigger greift für jeden Datenbankbenutzer – auch für den, dem die Tabellen gehören."""
    with pytest.raises(DBAPIError, match="unveraenderlich"):
        db.execute(text(statement.format(t=table)))
    db.rollback()


def test_audit_log_filters_search_and_readable_objects(admin: TestClient, manager: TestClient, stockroom):
    article = stockroom["article"]
    manager.patch(f"/api/v1/articles/{article['id']}", json={"notes": "Einzigartig-4711"})
    manager.post(
        "/api/v1/movements",
        json={"type": "out", "article_id": article["id"], "quantity": 2, "source_location_id": stockroom["a"]["id"]},
    )

    def entries(**params) -> list[dict]:
        return admin.get("/api/v1/audit", params={"page_size": 200, **params}).json()["items"]

    # Freitext findet den geänderten Wert; das Objekt trägt Artikelnummer und Bezeichnung
    found = entries(q="einzigartig-4711")
    assert len(found) == 1 and found[0]["action"] == "update"
    assert found[0]["entity_label"] == f"{article['article_number']} – {article['name']}"

    # Die Artikelnummer findet alles zu diesem Artikel – auch Buchungen, die sie selbst nicht enthalten
    mine = entries(q=article["article_number"])
    assert {e["action"] for e in mine} == {"create", "movement_in", "update", "movement_out"}
    assert {e["entity_id"] for e in mine} == {str(article["id"])}

    # Aktion: einzelne oder alle Lagerbewegungen
    movements = [e for e in entries(action="movement", entity_type="article") if e["entity_id"] == str(article["id"])]
    assert {e["action"] for e in movements} == {"movement_in", "movement_out"}
    assert all(e["action"] == "movement_out" for e in entries(action="movement_out"))

    # Benutzer und Zeitraum
    assert {e["username"] for e in entries(username="lager")} == {"lager"}
    assert entries(date_from="2999-01-01") == [] and entries(date_to="2000-01-01") == []
    assert len(entries(date_from="2000-01-01", date_to="2999-01-01", username="lager")) > 0
    assert entries(q="100%_gibt-es-nicht") == []  # Sonderzeichen sind keine Platzhalter

    facets = admin.get("/api/v1/audit/facets").json()
    assert (
        "lager" in facets["usernames"] and "article" in facets["entity_types"] and "movement_out" in facets["actions"]
    )
    assert manager.get("/api/v1/audit/facets").status_code == 403


def test_category_can_only_be_deleted_without_articles(
    admin: TestClient, manager: TestClient, reader: TestClient, stockroom
):
    article = stockroom["article"]
    empty = manager.post("/api/v1/categories", json={"name": f"Leer {article['article_number']}"}).json()
    target = manager.post("/api/v1/categories", json={"name": f"Ziel {article['article_number']}"}).json()

    counts = {c["id"]: c["article_count"] for c in reader.get("/api/v1/categories").json()}
    assert counts[empty["id"]] == 0 and counts[stockroom["category"]["id"]] >= 1

    # Leser dürfen nicht löschen
    assert reader.delete(f"/api/v1/categories/{empty['id']}").status_code == 403

    # Auch ein deaktivierter Artikel blockiert das Löschen
    assert manager.patch(f"/api/v1/articles/{article['id']}", json={"category_id": target["id"]}).status_code == 200
    assert manager.patch(f"/api/v1/articles/{article['id']}", json={"is_active": False}).status_code == 200
    blocked = manager.delete(f"/api/v1/categories/{target['id']}")
    assert blocked.status_code == 409
    assert "1 Artikel (davon 1 deaktiviert)" in blocked.json()["detail"]

    # Leere Kategorie: löschbar, im Audit-Trail festgehalten
    assert manager.delete(f"/api/v1/categories/{empty['id']}").status_code == 204
    assert all(c["id"] != empty["id"] for c in manager.get("/api/v1/categories?include_inactive=true").json())
    entry = admin.get("/api/v1/audit", params={"entity_type": "category", "action": "delete"}).json()["items"][0]
    assert str(entry["entity_id"]) == str(empty["id"]) and entry["changes"]["deleted"]["name"] == empty["name"]
    assert manager.delete(f"/api/v1/categories/{empty['id']}").status_code == 404

    # Nach dem Umhängen des Artikels ist auch die zweite Kategorie löschbar
    manager.patch(f"/api/v1/articles/{article['id']}", json={"category_id": stockroom["category"]["id"]})
    assert manager.delete(f"/api/v1/categories/{target['id']}").status_code == 204


def test_storage_location_can_only_be_deleted_when_empty_and_unbooked(
    admin: TestClient, manager: TestClient, stockroom
):
    site, loc_a, loc_b = stockroom["site"], stockroom["a"], stockroom["b"]
    spare = admin.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": "Reserve"}).json()

    usage = {loc["id"]: loc for loc in admin.get(f"/api/v1/storage-locations?site_id={site['id']}").json()}
    assert usage[loc_a["id"]]["article_count"] == 1 and usage[loc_a["id"]]["has_history"] is True
    assert usage[spare["id"]]["article_count"] == 0 and usage[spare["id"]]["has_history"] is False

    # Lagerverwalter ohne Stufe "administrativ" am Standort dürfen nicht löschen
    assert manager.delete(f"/api/v1/storage-locations/{spare['id']}").status_code == 403

    # Bestand blockiert
    blocked = admin.delete(f"/api/v1/storage-locations/{loc_a['id']}")
    assert blocked.status_code == 409 and "liegen noch 1 Artikel" in blocked.json()["detail"]

    # Leer, aber mit Buchungen: Historie verweist darauf
    article = stockroom["article"]
    moved = manager.post(
        "/api/v1/movements",
        json={
            "article_id": article["id"],
            "type": "transfer",
            "quantity": 10,
            "source_location_id": loc_a["id"],
            "target_location_id": loc_b["id"],
        },
    )
    assert moved.status_code == 201, moved.text
    booked = admin.delete(f"/api/v1/storage-locations/{loc_a['id']}")
    assert booked.status_code == 409 and "Buchungshistorie" in booked.json()["detail"]

    # Leer und nie gebucht: löschbar, im Audit-Trail
    assert admin.delete(f"/api/v1/storage-locations/{spare['id']}").status_code == 204
    assert admin.delete(f"/api/v1/storage-locations/{spare['id']}").status_code == 404
    entry = admin.get("/api/v1/audit", params={"entity_type": "storage_location", "action": "delete"}).json()["items"][
        0
    ]
    assert entry["changes"]["deleted"]["name"] == "Reserve"


def test_site_is_deleted_with_its_empty_locations_and_rules(admin: TestClient, manager: TestClient, stockroom):
    assert manager.delete(f"/api/v1/sites/{stockroom['site']['id']}").status_code == 403
    blocked = admin.delete(f"/api/v1/sites/{stockroom['site']['id']}")
    assert blocked.status_code == 409

    site = admin.post(
        "/api/v1/sites", json={"code": f"DEL{stockroom['article']['id']}", "name": "Wird geschlossen"}
    ).json()
    for name in ("Raum 1", "Raum 2"):
        admin.post("/api/v1/storage-locations", json={"site_id": site["id"], "name": name})
    rule = admin.post(
        "/api/v1/access/rules",
        json={"subject_type": "user", "subject": "lager", "site_id": site["id"], "level": "read"},
    )
    assert rule.status_code == 201, rule.text

    listed = next(s for s in admin.get("/api/v1/sites").json() if s["id"] == site["id"])
    assert listed["article_count"] == 0 and listed["has_history"] is False

    assert admin.delete(f"/api/v1/sites/{site['id']}").status_code == 204
    assert all(s["id"] != site["id"] for s in admin.get("/api/v1/sites?include_inactive=true").json())
    assert not admin.get(f"/api/v1/storage-locations?site_id={site['id']}&include_inactive=true").json()
    assert all(r.get("site_id") != site["id"] for r in admin.get("/api/v1/access/rules").json())
    entry = admin.get("/api/v1/audit", params={"entity_type": "site", "action": "delete"}).json()["items"][0]
    assert entry["changes"]["deleted"]["storage_locations"] == ["Raum 1", "Raum 2"]
    assert entry["changes"]["deleted"]["access_rules"] == 1
