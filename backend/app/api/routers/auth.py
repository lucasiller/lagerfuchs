import base64
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import quote

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.deps import (
    SESSION_COOKIE,
    AdminUser,
    AnyUser,
    AppSettings,
    DbSession,
    clear_session_cookie,
    get_directory,
    get_entra_client,
    set_session_cookie,
)
from app.api.schemas import AuthConfigOut, LoginRequest, LoginResponse, SessionOut, UserOut
from app.application import auth, localadmin, sessions
from app.domain.entities import DirectoryPort
from app.domain.errors import DomainError
from app.infrastructure.entra.client import EntraClient

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Anmeldung"])

# Kurzlebiges, signiertes Cookie, das die Anmeldung bei Microsoft an diesen Browser bindet
OIDC_COOKIE = "lagerfuchs_oidc"
OIDC_COOKIE_PATH = "/api/v1/auth/entra"
OIDC_TTL_SECONDS = 600


def _client(request: Request) -> tuple[str | None, str | None]:
    return (request.client.host if request.client else None), request.headers.get("user-agent")


@router.get("/auth/config", response_model=AuthConfigOut, summary="Welche Anmeldeverfahren sind aktiv?")
def auth_config(db: DbSession, settings: AppSettings) -> AuthConfigOut:
    return AuthConfigOut(
        ldap=settings.ldap_enabled,
        entra=settings.entra_enabled,
        local=localadmin.is_enabled(db),
        notice=settings.login_notice,
    )


@router.post("/auth/login", response_model=LoginResponse, summary="Anmeldung per LDAP/Active Directory")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    directory: Annotated[DirectoryPort, Depends(get_directory)],
) -> LoginResponse:
    client_ip, user_agent = _client(request)
    # Zuerst der lokale Administrator (Notfall- und Einrichtungskonto), sonst das Verzeichnis
    user = localadmin.try_login(db, settings, body.username, body.password, client_ip)
    via = "local"
    if user is None:
        if not settings.ldap_enabled:
            # Gleiche Antwort wie bei falschem Passwort: verrät nicht, ob es ein lokales Konto gibt
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Benutzername oder Passwort ist falsch")
        user = auth.login(directory, settings, body.username, body.password, client_ip)
        via = "ldap"
    token = sessions.create(db, user, settings, via=via, client_ip=client_ip, user_agent=user_agent)
    set_session_cookie(response, token, settings)
    # Über die Sitzung auflösen: erst dort werden die Lager-Berechtigungen berechnet
    return LoginResponse(user=UserOut.from_user(sessions.resolve(db, token, settings, directory) or user))


@router.post(
    "/auth/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Abmelden (beendet die Sitzung serverseitig)"
)
def logout(request: Request, response: Response, db: DbSession, settings: AppSettings) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        sessions.end_own(db, token)
    clear_session_cookie(response, settings)


@router.get("/auth/me", response_model=UserOut, summary="Angemeldeter Benutzer")
def me(user: AnyUser) -> UserOut:
    return UserOut.from_user(user)


# --- Microsoft Entra ID --------------------------------------------------------------


@router.get("/auth/entra/login", summary="Anmeldung über Microsoft Entra ID starten", status_code=302)
def entra_login(settings: AppSettings, entra: Annotated[EntraClient, Depends(get_entra_client)]) -> RedirectResponse:
    if not settings.entra_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Die Anmeldung über Microsoft ist deaktiviert")
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    cookie = jwt.encode(
        {
            "state": state,
            "nonce": nonce,
            "verifier": verifier,
            "exp": datetime.now(UTC) + timedelta(seconds=OIDC_TTL_SECONDS),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    response = RedirectResponse(
        entra.authorization_url(state=state, nonce=nonce, code_challenge=challenge), status_code=302
    )
    response.set_cookie(
        OIDC_COOKIE,
        cookie,
        max_age=OIDC_TTL_SECONDS,
        path=OIDC_COOKIE_PATH,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return response


def _back_to_app(fragment: str) -> RedirectResponse:
    # Das Fragment wird nie an einen Server gesendet und taucht in keinem Log auf
    response = RedirectResponse(f"/#{fragment}", status_code=302)
    response.delete_cookie(OIDC_COOKIE, path=OIDC_COOKIE_PATH)
    return response


@router.get("/auth/entra/callback", summary="Rückkehr von der Microsoft-Anmeldung", status_code=302)
def entra_callback(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    entra: Annotated[EntraClient, Depends(get_entra_client)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    lagerfuchs_oidc: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    if not settings.entra_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Die Anmeldung über Microsoft ist deaktiviert")

    def fail(message: str) -> RedirectResponse:
        return _back_to_app(f"login_error={quote(message)}")

    if error:
        # z. B. Abbruch durch den Benutzer oder Ablehnung durch Conditional Access
        logger.warning("Entra-Anmeldung abgelehnt", extra={"error": error, "description": error_description})
        return fail("Die Microsoft-Anmeldung wurde abgebrochen oder abgelehnt")
    if not code or not state or not lagerfuchs_oidc:
        return fail("Die Anmeldung ist abgelaufen – bitte erneut versuchen")
    try:
        pending = jwt.decode(lagerfuchs_oidc, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return fail("Die Anmeldung ist abgelaufen – bitte erneut versuchen")
    if not secrets.compare_digest(str(pending.get("state", "")), state):
        logger.warning("Entra-Rückkehr mit unbekanntem state")
        return fail("Die Anmeldung konnte nicht zugeordnet werden – bitte erneut versuchen")

    client_ip, user_agent = _client(request)
    try:
        identity = entra.redeem(code=code, code_verifier=pending["verifier"], nonce=pending["nonce"])
        user = auth.login_entra(identity, settings, client_ip)
    except DomainError as exc:
        return fail(exc.message)
    token = sessions.create(db, user, settings, via="entra", client_ip=client_ip, user_agent=user_agent)
    response = _back_to_app("login=ok")
    set_session_cookie(response, token, settings)
    return response


# --- Sitzungsverwaltung (Administratoren) -------------------------------------------


@router.get("/sessions", response_model=list[SessionOut], summary="Aktive Sitzungen (nur Administratoren)")
def list_sessions(db: DbSession, settings: AppSettings, admin: AdminUser) -> list[SessionOut]:
    return [
        SessionOut.model_validate(s).model_copy(update={"current": s.id == admin.session_id})
        for s in sessions.list_active(db, settings)
    ]


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sitzung widerrufen (nur Administratoren)",
)
def revoke_session(session_id: int, db: DbSession, admin: AdminUser) -> None:
    sessions.revoke(db, admin, session_id)
