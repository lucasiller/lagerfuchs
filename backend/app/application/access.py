"""Lager-Berechtigungen: Zugriffsstufen je Standort.

Grundsatz
  - Die Anmeldung und die Grundrolle kommen weiterhin aus dem Verzeichnis (AD-Gruppe bzw.
    Entra-App-Rolle): Administrator, Lagerverwalter, Leser.
  - Ohne eigene Regel gilt die Grundrolle für ALLE Standorte
    (Lagerverwalter = ändernd, Leser = lesend).
  - Sobald für einen Benutzer – direkt oder über eine seiner Gruppen – Regeln bestehen,
    gelten für ihn NUR noch diese Regeln: Standorte ohne Regel sind dann nicht sichtbar.
  - Für einen Standort zählt zuerst die Regel für genau diesen Standort, sonst die Regel
    "alle Standorte". Eine Regel für den Benutzer selbst geht einer Gruppenregel vor;
    unter mehreren Gruppenregeln gewinnt die höchste Stufe.
  - Administratoren (Grundrolle) sind überall administrativ und können nicht ausgesperrt werden.
"""

from collections.abc import Iterable

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application import audit
from app.domain.entities import Access, CurrentUser
from app.domain.enums import AccessLevel, Role
from app.domain.errors import AccessDeniedError, ConflictError, NotFoundError, RuleViolationError
from app.infrastructure.db.models import AccessRule, Site, UserSession

BASE_LEVEL = {Role.ADMIN: AccessLevel.ADMIN, Role.MANAGER: AccessLevel.WRITE, Role.READER: AccessLevel.READ}


def normalize(subject: str) -> str:
    """Einheitliche Schreibweise für Anmeldenamen, Gruppen-DNs, App-Rollen und Gruppen-IDs."""
    return ",".join(part.strip() for part in subject.strip().lower().split(","))


def _pick(rules: list[AccessRule]) -> AccessLevel | None:
    if not rules:
        return None
    personal = [r for r in rules if r.subject_type == "user"]
    return max(AccessLevel.from_key(r.level) for r in (personal or rules))


def evaluate(db: Session, username: str, groups: Iterable[str], directory_role: Role) -> Access:
    """Wirksame Rechte eines Benutzers aus Grundrolle und Regeln."""
    if directory_role == Role.ADMIN:
        return Access(global_admin=True, default=AccessLevel.ADMIN)
    group_list = list(groups)
    conditions = [and_(AccessRule.subject_type == "user", AccessRule.subject == normalize(username))]
    if group_list:
        conditions.append(and_(AccessRule.subject_type == "group", AccessRule.subject.in_(group_list)))
    rules = list(db.scalars(select(AccessRule).where(or_(*conditions))))
    if not rules:
        return Access(default=BASE_LEVEL[directory_role])

    default = _pick([r for r in rules if r.site_id is None]) or AccessLevel.NONE
    sites = {}
    for site_id in {r.site_id for r in rules if r.site_id is not None}:
        sites[site_id] = _pick([r for r in rules if r.site_id == site_id])
    return Access(default=default, sites=sites)


def effective_role(access: Access) -> Role:
    """Rolle für Anzeige und grobe Prüfung: höchste Stufe, die der Benutzer irgendwo hat."""
    if access.global_admin:
        return Role.ADMIN
    return Role.MANAGER if access.max_level >= AccessLevel.WRITE else Role.READER


def visible_sites(db: Session, user: CurrentUser) -> frozenset[int] | None:
    """IDs der Standorte, die der Benutzer sehen darf; None = alle."""
    if user.access.global_admin or (not user.access.sites and user.access.default >= AccessLevel.READ):
        return None
    return user.access.visible(db.scalars(select(Site.id)))


def require(user: CurrentUser, site_id: int, level: AccessLevel, what: str) -> None:
    if user.access.level(site_id) < level:
        raise AccessDeniedError(f"Keine Berechtigung: {what}")


# --- Regeln pflegen (nur Administratoren) --------------------------------------------


def list_rules(db: Session) -> list[AccessRule]:
    return list(
        db.scalars(select(AccessRule).order_by(AccessRule.subject_type.desc(), AccessRule.subject, AccessRule.site_id))
    )


def create_rule(
    db: Session,
    admin: CurrentUser,
    *,
    subject_type: str,
    subject: str,
    label: str | None,
    site_id: int | None,
    level: AccessLevel,
) -> AccessRule:
    subject = normalize(subject)
    if not subject:
        raise RuleViolationError("Benutzer bzw. Gruppe muss angegeben werden")
    if site_id is not None and db.get(Site, site_id) is None:
        raise RuleViolationError("Standort existiert nicht")
    rule = AccessRule(
        subject_type=subject_type,
        subject=subject,
        label=(label or "").strip() or None,
        site_id=site_id,
        level=level.key,
        created_by=admin.username,
    )
    db.add(rule)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "Für diese Kombination aus Benutzer/Gruppe und Standort gibt es bereits eine Regel"
        ) from exc
    audit.record(
        db,
        admin,
        "create",
        "access_rule",
        rule.id,
        {"subject_type": subject_type, "subject": subject, "site_id": site_id, "level": level.key},
    )
    db.commit()
    db.refresh(rule)
    return rule


def delete_rule(db: Session, admin: CurrentUser, rule_id: int) -> None:
    rule = db.get(AccessRule, rule_id)
    if rule is None:
        raise NotFoundError("Regel nicht gefunden")
    audit.record(
        db,
        admin,
        "delete",
        "access_rule",
        rule.id,
        {"subject_type": rule.subject_type, "subject": rule.subject, "site_id": rule.site_id, "level": rule.level},
    )
    db.delete(rule)
    db.commit()


def known_subjects(db: Session) -> dict[str, list[dict[str, str]]]:
    """Benutzer und Gruppen, die sich schon einmal angemeldet haben – als Auswahlhilfe."""
    latest = (
        select(UserSession.username, func.max(UserSession.id).label("id")).group_by(UserSession.username).subquery()
    )
    sessions = list(db.scalars(select(UserSession).join(latest, latest.c.id == UserSession.id)))
    users = [{"subject": s.username, "label": s.display_name} for s in sorted(sessions, key=lambda s: s.username)]
    groups = sorted({g for s in sessions for g in (s.groups or [])})
    return {"users": users, "groups": [{"subject": g, "label": g.split(",")[0].removeprefix("cn=")} for g in groups]}
