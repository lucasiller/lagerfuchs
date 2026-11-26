# syntax=docker/dockerfile:1
# Mehrstufiges Image: "dev" (Hot-Reload, Testwerkzeuge) und "prod" (schlank).

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=8
# Sicherheitsupdates des Basis-Images einspielen (der Image-Scan der Pipeline prüft das)
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --create-home app
WORKDIR /app
# constraints.txt schreibt die Version JEDES Pakets fest (auch der indirekten Abhängigkeiten),
# damit jeder Build dieselben Versionen installiert. Aktualisieren: siehe docs/10-sicherheit.md
COPY requirements.txt constraints.txt ./
RUN pip install -r requirements.txt -c constraints.txt
EXPOSE 8000
# entrypoint.sh führt die Datenbankmigrationen aus und startet danach CMD
ENTRYPOINT ["sh", "/app/entrypoint.sh"]

FROM base AS dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt -c constraints.txt
COPY . .
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "*"]

FROM base AS prod
COPY . .
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "*"]
