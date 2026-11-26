"""Microsoft Entra ID per OpenID Connect (Authorization Code Flow mit PKCE).

Ablauf:
  1. Der Browser wird zur Microsoft-Anmeldung geleitet (authorization_url).
  2. Entra prüft Benutzer, MFA und Conditional Access (z. B. "nur konforme Dienstgeräte")
     und leitet mit einem einmaligen Code zurück.
  3. Das Backend tauscht den Code gegen ein ID-Token (redeem) und prüft dessen Signatur,
     Aussteller, Empfänger und Nonce.
Das Client-Secret bleibt im Backend; im Browser landet nur das Lagerfuchs-eigene Sitzungstoken.
"""

import logging
from functools import lru_cache
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import Settings
from app.domain.entities import EntraIdentity
from app.domain.errors import AuthenticationError, DirectoryUnavailableError

logger = logging.getLogger(__name__)

SCOPE = "openid profile email"


@lru_cache
def _jwks_client(jwks_uri: str) -> jwt.PyJWKClient:
    # Signaturschlüssel von Microsoft werden zwischengespeichert
    return jwt.PyJWKClient(jwks_uri, cache_keys=True, lifespan=3600)


class EntraClient:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._authority = f"https://login.microsoftonline.com/{settings.entra_tenant_id}"

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        params = {
            "client_id": self._s.entra_client_id,
            "response_type": "code",
            "redirect_uri": self._s.entra_callback_url,
            "response_mode": "query",
            "scope": SCOPE,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if self._s.entra_login_prompt:
            params["prompt"] = self._s.entra_login_prompt
        query = urlencode(params)
        return f"{self._authority}/oauth2/v2.0/authorize?{query}"

    def redeem(self, *, code: str, code_verifier: str, nonce: str) -> EntraIdentity:
        try:
            response = httpx.post(
                f"{self._authority}/oauth2/v2.0/token",
                data={
                    "client_id": self._s.entra_client_id,
                    "client_secret": self._s.entra_client_secret,
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self._s.entra_callback_url,
                    "code_verifier": code_verifier,
                    "scope": SCOPE,
                },
                timeout=15,
            )
        except httpx.HTTPError as exc:
            logger.error("Entra-Token-Endpunkt nicht erreichbar", extra={"error": str(exc)})
            raise DirectoryUnavailableError("Microsoft-Anmeldung nicht erreichbar") from exc

        payload = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        if response.status_code != 200 or "id_token" not in payload:
            logger.warning(
                "Entra-Code konnte nicht eingelöst werden",
                extra={
                    "status": response.status_code,
                    "error": payload.get("error"),
                    "codes": payload.get("error_codes"),
                },
            )
            raise AuthenticationError("Microsoft-Anmeldung fehlgeschlagen")

        claims = self._validate(payload["id_token"], nonce)
        username = claims.get("preferred_username") or claims.get("upn") or claims.get("email")
        if not username:
            raise AuthenticationError("Das Microsoft-Konto liefert keinen Benutzernamen")
        return EntraIdentity(
            username=str(username).lower(),
            display_name=claims.get("name") or str(username),
            email=claims.get("email") or (str(username) if "@" in str(username) else None),
            roles=[str(r) for r in claims.get("roles") or []],
            group_ids=[str(g) for g in claims.get("groups") or []],
        )

    def _validate(self, id_token: str, nonce: str) -> dict:
        try:
            signing_key = _jwks_client(f"{self._authority}/discovery/v2.0/keys").get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self._s.entra_client_id,
                issuer=f"{self._authority}/v2.0",
                options={"require": ["exp", "iat", "aud", "iss"]},
            )
        except jwt.PyJWKClientConnectionError as exc:
            raise DirectoryUnavailableError("Microsoft-Anmeldung nicht erreichbar") from exc
        except jwt.PyJWTError as exc:
            logger.warning("Ungültiges Entra-ID-Token", extra={"error": str(exc)})
            raise AuthenticationError("Microsoft-Anmeldung fehlgeschlagen") from exc
        if claims.get("nonce") != nonce or claims.get("tid") != self._s.entra_tenant_id:
            logger.warning("Entra-ID-Token mit falscher Nonce oder falschem Mandanten")
            raise AuthenticationError("Microsoft-Anmeldung fehlgeschlagen")
        return claims


def check_entra(settings: Settings) -> list[tuple[str, bool, str]]:
    """Verbindungstest ohne Benutzeranmeldung: Gibt es den Mandanten, und stimmen
    Anwendungs-ID und geheimer Schlüssel? Liefert (Prüfung, bestanden, Erläuterung)."""
    authority = f"https://login.microsoftonline.com/{settings.entra_tenant_id}"
    results: list[tuple[str, bool, str]] = []
    try:
        discovery = httpx.get(f"{authority}/v2.0/.well-known/openid-configuration", timeout=10)
    except httpx.HTTPError as exc:
        return [("Microsoft-Anmeldedienst erreichbar", False, f"Keine Verbindung: {exc.__class__.__name__}")]
    if discovery.status_code != 200:
        return [("Mandant gefunden", False, "Die Verzeichnis-ID (Mandant) ist bei Microsoft nicht bekannt")]
    results.append(("Mandant gefunden", True, settings.entra_tenant_id))

    # Client-Credentials-Anfrage: prüft Anwendungs-ID und Schlüssel, braucht keine Berechtigungen
    try:
        token = httpx.post(
            f"{authority}/oauth2/v2.0/token",
            data={
                "client_id": settings.entra_client_id,
                "client_secret": settings.entra_client_secret,
                "grant_type": "client_credentials",
                "scope": "https://graph.microsoft.com/.default",
            },
            timeout=15,
        )
    except httpx.HTTPError as exc:
        return [*results, ("Anwendung und Schlüssel gültig", False, f"Keine Verbindung: {exc.__class__.__name__}")]
    if token.status_code == 200:
        results.append(("Anwendung und Schlüssel gültig", True, "Microsoft hat die Zugangsdaten akzeptiert"))
    else:
        body = token.json() if token.headers.get("content-type", "").startswith("application/json") else {}
        codes = body.get("error_codes") or []
        hint = {
            7000215: "Der geheime Clientschlüssel ist falsch (Wert, nicht die Schlüssel-ID eintragen)",
            7000222: "Der geheime Clientschlüssel ist abgelaufen",
            700016: "Die Anwendungs-ID (Client) gibt es in diesem Mandanten nicht",
        }
        text = next((hint[c] for c in codes if c in hint), body.get("error_description", "Zugangsdaten abgelehnt"))
        results.append(("Anwendung und Schlüssel gültig", False, str(text).split("\r\n")[0][:300]))
    results.append(
        ("Umleitungs-URI", True, f"In der App-Registrierung muss eingetragen sein: {settings.entra_callback_url}")
    )
    return results
