"""Demodaten für die Entwicklungs- und Präsentationsumgebung.

    docker compose exec backend python -m app.seed

Läuft nur, solange noch keine Artikel existieren, und verweigert den Start
in Produktion.
"""

import sys

from sqlalchemy import select

from app.application import articles, masterdata
from app.core.config import get_settings
from app.domain.entities import Access, CurrentUser
from app.domain.enums import AccessLevel, Role
from app.infrastructure.db.models import Article, Category, Manufacturer, Site, StorageLocation
from app.infrastructure.db.session import get_sessionmaker

SEED_USER = CurrentUser(
    username="seed",
    display_name="Demodaten",
    email=None,
    role=Role.ADMIN,
    access=Access(global_admin=True, default=AccessLevel.ADMIN),
)

SITES = {
    "RZ1": ("Rechenzentrum 1", ["Lagerraum A", "Schrank Netzwerk", "Schrank Storage"]),
    "RZ2": ("Rechenzentrum 2", ["Lagerraum", "Schrank Ersatzteile"]),
    "TL": ("Techniklager Zentrale", ["Regal 1", "Regal 2", "Werkzeugschrank"]),
}
MANUFACTURERS = ["Cisco", "Dell", "NetApp", "Brocade", "Finisar", "Panduit", "Knipex"]

# (Nummer, Bezeichnung, Kategorie, Hersteller, Kabellänge, Einheit, Mindestbestand, Standort, Lagerort, Bestand)
ARTICLES = [
    (
        "NK-CAT6A-020",
        "Patchkabel Cat6a S/FTP 2 m grau",
        "Netzwerkkabel",
        "Panduit",
        2,
        "Stk",
        20,
        "RZ1",
        "Schrank Netzwerk",
        45,
    ),
    (
        "NK-CAT6A-050",
        "Patchkabel Cat6a S/FTP 5 m grau",
        "Netzwerkkabel",
        "Panduit",
        5,
        "Stk",
        20,
        "RZ1",
        "Schrank Netzwerk",
        12,
    ),
    ("DAC-25G-030", "DAC-Kabel SFP28 25G 3 m", "DAC-Kabel", "Cisco", 3, "Stk", 8, "RZ1", "Schrank Netzwerk", 10),
    ("DAC-100G-010", "DAC-Kabel QSFP28 100G 1 m", "DAC-Kabel", "Dell", 1, "Stk", 4, "RZ2", "Lagerraum", 2),
    (
        "FC-OM4-LC-050",
        "LWL-Patchkabel OM4 LC/LC 5 m",
        "Fibre-Channel-Kabel",
        "Panduit",
        5,
        "Stk",
        10,
        "RZ1",
        "Schrank Storage",
        30,
    ),
    ("SFP-10G-SR", "SFP+ 10GBASE-SR 850 nm", "SFP-Module", "Finisar", None, "Stk", 10, "RZ1", "Schrank Netzwerk", 14),
    (
        "SFP-FC-32G-SW",
        "SFP+ Fibre Channel 32G SW",
        "SFP-Module",
        "Brocade",
        None,
        "Stk",
        6,
        "RZ2",
        "Schrank Ersatzteile",
        3,
    ),
    ("QSFP-100G-SR4", "QSFP28 100GBASE-SR4", "Transceiver", "Cisco", None, "Stk", 4, "RZ1", "Schrank Netzwerk", 6),
    ("SRV-PSU-750", "Netzteil 750 W Hot-Plug", "Serverkomponenten", "Dell", None, "Stk", 2, "TL", "Regal 1", 4),
    ("SRV-DIMM-64G", "DDR5 RDIMM 64 GB", "Serverkomponenten", "Dell", None, "Stk", 4, "TL", "Regal 1", 8),
    ("STO-SSD-3T8", "SAS-SSD 3,8 TB", "Storage-Komponenten", "NetApp", None, "Stk", 2, "RZ1", "Schrank Storage", 1),
    ("ZUB-KLETT-25M", "Klettband 25 m Rolle", "Zubehör", "Panduit", None, "Rolle", 3, "TL", "Regal 2", 7),
    ("WZ-CRIMP-RJ45", "Crimpzange RJ45", "Werkzeuge", "Knipex", None, "Stk", 1, "TL", "Werkzeugschrank", 2),
]


def main() -> int:
    if get_settings().is_production:
        print("Abbruch: Demodaten werden in Produktion nicht eingespielt.")
        return 1

    with get_sessionmaker()() as db:
        if db.scalar(select(Article.id).limit(1)) is not None:
            print("Es existieren bereits Artikel – keine Demodaten eingespielt.")
            return 0

        # Stammdaten nur anlegen, wenn sie fehlen (das Skript darf nach einem Abbruch erneut laufen)
        locations: dict[tuple[str, str], int] = {}
        for code, (name, location_names) in SITES.items():
            site = db.scalar(select(Site).where(Site.code == code)) or masterdata.create(
                db, SEED_USER, Site, "site", {"code": code, "name": name}
            )
            for location_name in location_names:
                loc = db.scalar(
                    select(StorageLocation).where(
                        StorageLocation.site_id == site.id, StorageLocation.name == location_name
                    )
                ) or masterdata.create(
                    db, SEED_USER, StorageLocation, "storage_location", {"site_id": site.id, "name": location_name}
                )
                locations[(code, location_name)] = loc.id

        manufacturers = {}
        for name in MANUFACTURERS:
            manufacturer = db.scalar(select(Manufacturer).where(Manufacturer.name == name)) or masterdata.create(
                db, SEED_USER, Manufacturer, "manufacturer", {"name": name}
            )
            manufacturers[name] = manufacturer.id
        categories = {c.name: c.id for c in db.scalars(select(Category))}

        for number, name, category, manufacturer, length, unit, min_stock, site, location, stock in ARTICLES:
            articles.create_article(
                db,
                SEED_USER,
                {
                    "article_number": number,
                    "name": name,
                    "category_id": categories[category],
                    "manufacturer_id": manufacturers[manufacturer],
                    "cable_length_m": length,
                    "unit": unit,
                    "min_stock": min_stock,
                },
                initial_stock=stock,
                storage_location_id=locations[(site, location)],
            )
        print(f"Demodaten eingespielt: {len(SITES)} Standorte, {len(ARTICLES)} Artikel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
