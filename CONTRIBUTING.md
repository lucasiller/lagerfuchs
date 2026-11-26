# Mitmachen

Danke, dass du Lagerfuchs verbessern willst! Fehlerberichte, Ideen und Pull Requests sind willkommen.

## Fehler melden und Ideen

- **Fehler:** ein Issue mit Version (`grep APP_VERSION /opt/lagerfuchs/.env`), den Schritten zum
  Nachstellen und dem passenden Log (`docker compose logs backend`). Bitte vorher Passwörter,
  Hostnamen und Benutzernamen aus dem Log entfernen.
- **Sicherheitslücken** bitte nicht als öffentliches Issue melden, sondern wie in [SECURITY.md](SECURITY.md) beschrieben.

## Entwicklungsumgebung

```bash
cp .env.example .env
bash scripts/gen-cert.sh lagerfuchs.lab.local
docker compose up -d --build
docker compose exec backend python -m app.seed
```

Backend und Frontend laufen mit Hot-Reload, ein Test-LDAP mit Beispielbenutzern ist dabei
(siehe [docs/03-installation-lagerfuchs.md](docs/03-installation-lagerfuchs.md), Abschnitt Entwicklung).

## Vor dem Pull Request

```bash
docker compose exec -T backend sh -c "ruff check . && ruff format --check . && pytest -q"
docker compose exec -T frontend npm run -s typecheck
```

- Neue Funktionen bitte mit Tests (`backend/tests/`).
- Datenbankänderungen nur über eine neue Alembic-Migration; bestehende Migrationen nie ändern.
- Buchungshistorie und Audit-Trail sind unveränderlich – daran bitte nichts aufweichen.
- Oberflächentexte und Dokumentation sind auf Deutsch, Bezeichner im Code auf Englisch.

Mit einem Pull Request stimmst du zu, dass dein Beitrag unter der [AGPL-3.0](LICENSE) veröffentlicht wird.
