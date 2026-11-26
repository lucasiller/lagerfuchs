from enum import IntEnum, StrEnum


class Role(StrEnum):
    ADMIN = "admin"  # Administrator
    MANAGER = "manager"  # Lagerverwalter
    READER = "reader"  # Leser


class MovementType(StrEnum):
    IN = "in"  # Wareneingang
    OUT = "out"  # Warenausgang
    TRANSFER = "transfer"  # Umlagerung


class AccessLevel(IntEnum):
    """Zugriffsstufe auf einen Standort – höhere Stufen schließen die niedrigeren ein."""

    NONE = 0  # kein Zugriff
    READ = 1  # lesend
    WRITE = 2  # ändernd: buchen, Artikel pflegen
    ADMIN = 3  # administrativ: zusätzlich Lagerorte des Standorts verwalten

    @property
    def key(self) -> str:
        return self.name.lower()

    @classmethod
    def from_key(cls, key: str) -> "AccessLevel":
        return cls[key.upper()]
