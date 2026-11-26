"""Server-Sitzungen: anlegen, bei jeder Anfrage prüfen, widerrufen.

Eine Sitzung endet durch Abmelden, Widerruf durch einen Administrator, Inaktivität
(SESSION_IDLE_MINUTES), die Höchstdauer (SESSION_MAX_HOURS) oder – bei AD-Anmeldung –
wenn das Konto die Lagerfuchs-Rolle verliert (Prüfung alle SESSION_RECHECK_MINUTES).
"""

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application import access, audit
from app.application.auth import resolve_role
from app.core.config import Settings
from app.domain.entities import CurrentUser, DirectoryPort
from app.domain.enums import Role
from app.domain.errors import DirectoryUnavailableError, NotFoundError
from app.infrastructure.db.models import UserSession

logger = logging.getLogger(__name__)

# last_seen_at wird höchstens so oft geschrieben – spart einen Schreibzugriff pro Anfrage
TOUCH_INTERVAL = timedelta(seconds=60)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(
    db: Session,
    user: CurrentUser,
    settings: Settings,
    *,
    via: str,
    client_ip: str | None,
    user_agent: str | None,
) -> str:
    """Legt eine Sitzung an und liefert das Token, das einmalig als Cookie gesetzt wird."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    db.add(
        UserSession(
            token_hash=_hash(token),
            username=user.username,
            display_name=user.display_name[:200],
            email=user.email,
            role=user.role.value,
            auth_via=via,
            created_at=now,
            last_seen_at=now,
            role_checked_at=now,
            expires_at=now + timedelta(hours=settings.session_max_hours),
            client_ip=client_ip,
            user_agent=(user_agent or "")[:300] or None,
            groups=list(user.groups),
        )
    )
    db.commit()
    return token


def _end(db: Session, session: UserSession, reason: str) -> None:
    session.revoked_at = datetime.now(UTC)
    session.revoked_by = reason
    db.commit()
    logger.info("Sitzung beendet", extra={"user": session.username, "session_id": session.id, "reason": reason})


def _recheck_role(db: Session, session: UserSession, settings: Settings, directory: DirectoryPort) -> bool:
    """Prüft die Rolle eines AD-Kontos erneut. False = Sitzung wurde beendet."""
    try:
        groups = directory.lookup_groups(session.username)
    except DirectoryUnavailableError:
        # AD kurz nicht erreichbar: Sitzung behalten, beim nächsten Mal erneut prüfen
        logger.warning(
            "Rollenprüfung nicht möglich – Verzeichnisdienst nicht erreichbar", extra={"user": session.username}
        )
        return True
    role = resolve_role(groups, settings) if groups is not None else None
    if role is None:
        _end(db, session, "rolle-entzogen")
        return False
    if role.value != session.role:
        logger.info("Rolle geändert", extra={"user": session.username, "old": session.role, "new": role.value})
        session.role = role.value
    # Gruppen aktualisieren: Sie bestimmen die Lager-Berechtigungen
    session.groups = [access.normalize(g) for g in groups or []]
    session.role_checked_at = datetime.now(UTC)
    db.commit()
    return True


def resolve(db: Session, token: str, settings: Settings, directory: DirectoryPort) -> CurrentUser | None:
    """Liefert den Benutzer zur Sitzung oder None, wenn sie nicht (mehr) gültig ist."""
    session = db.scalar(select(UserSession).where(UserSession.token_hash == _hash(token)))
    if session is None or session.revoked_at is not None:
        return None
    now = datetime.now(UTC)
    if now >= session.expires_at:
        _end(db, session, "hoechstdauer")
        return None
    if now - session.last_seen_at > timedelta(minutes=settings.session_idle_minutes):
        _end(db, session, "inaktivitaet")
        return None
    if (
        settings.ldap_enabled
        and session.auth_via == "ldap"
        and now - session.role_checked_at > timedelta(minutes=settings.session_recheck_minutes)
    ):
        if not _recheck_role(db, session, settings, directory):
            return None
    if now - session.last_seen_at > TOUCH_INTERVAL:
        session.last_seen_at = now
        db.commit()
    # Wirksame Rechte bei jeder Anfrage neu berechnen: Geänderte Regeln gelten sofort
    groups = tuple(session.groups or [])
    rights = access.evaluate(db, session.username, groups, Role(session.role))
    return CurrentUser(
        username=session.username,
        display_name=session.display_name,
        email=session.email,
        role=access.effective_role(rights),
        session_id=session.id,
        groups=groups,
        access=rights,
    )


def end_own(db: Session, token: str) -> None:
    """Abmelden: beendet die eigene Sitzung."""
    session = db.scalar(select(UserSession).where(UserSession.token_hash == _hash(token)))
    if session is not None and session.revoked_at is None:
        _end(db, session, "abgemeldet")


def revoke(db: Session, admin: CurrentUser, session_id: int) -> None:
    """Widerruf durch einen Administrator (wird im Audit-Trail festgehalten)."""
    session = db.get(UserSession, session_id)
    if session is None or session.revoked_at is not None:
        raise NotFoundError("Sitzung nicht gefunden oder bereits beendet")
    audit.record(db, admin, "revoke", "session", session.id, {"username": session.username})
    _end(db, session, f"widerruf:{admin.username}")


def list_active(db: Session, settings: Settings) -> list[UserSession]:
    now = datetime.now(UTC)
    idle_limit = now - timedelta(minutes=settings.session_idle_minutes)
    return list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                UserSession.last_seen_at > idle_limit,
            )
            .order_by(UserSession.last_seen_at.desc())
        )
    )
