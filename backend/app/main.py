"""Einstiegspunkt der FastAPI-Anwendung."""

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy.exc import IntegrityError

from app import __version__
from app.api.routers import admin, articles, auth, masterdata, misc, movements, system, transfer
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.errors import DomainError

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("lagerfuchs")

app = FastAPI(
    title="Lagerfuchs API",
    description="Lagerbestandsverwaltung für Infrastrukturkomponenten",
    version=__version__,
    # Swagger ist in Produktion standardmäßig aus (API_DOCS_ENABLED)
    docs_url="/api/docs" if settings.docs_enabled else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.docs_enabled else None,
)

API_PREFIX = "/api/v1"
for module in (auth, articles, masterdata, movements, transfer, admin, system, misc):
    app.include_router(module.router, prefix=API_PREFIX)

# Prometheus-Metriken unter /metrics – wird vom Reverse Proxy NICHT nach außen
# durchgereicht (nur /api/), ist also nur im Docker-Netz erreichbar.
Instrumentator(excluded_handlers=["/metrics", f"{API_PREFIX}/health/.*"]).instrument(app).expose(
    app, endpoint="/metrics", include_in_schema=False
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "Lagerfuchs"


@app.middleware("http")
async def csrf_and_access_log(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    start = time.perf_counter()

    # CSRF-Schutz: Schreibende Anfragen müssen einen eigenen Header tragen. Eine fremde
    # Webseite kann ihn nicht mitsenden (kein CORS freigegeben) – das Sitzungs-Cookie
    # allein genügt also nie, um etwas zu ändern.
    if (
        request.method in UNSAFE_METHODS
        and request.url.path.startswith("/api/")
        and request.headers.get(CSRF_HEADER) != CSRF_VALUE
    ):
        response = JSONResponse(status_code=403, content={"detail": "Anfrage abgelehnt (CSRF-Schutz)"})
    else:
        response = await call_next(request)

    if not request.url.path.startswith((f"{API_PREFIX}/health", "/metrics")):
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                "client_ip": request.client.host if request.client else None,
            },
        )
    response.headers["x-request-id"] = request_id
    return response


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("Integritätsverletzung", extra={"error": str(exc.orig)})
    return JSONResponse(
        status_code=409,
        content={"detail": "Eintrag existiert bereits oder wird noch von anderen Daten verwendet"},
    )
