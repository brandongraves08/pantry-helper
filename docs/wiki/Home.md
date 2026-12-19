# Pantry Helper Wiki

Pantry Helper is an event-driven pantry inventory system that combines an ESP32 camera node, a FastAPI backend, background workers, and a React PWA to turn shelf photos (and barcode scans) into inventory state, shopping suggestions, and meal-planning signals.

## What this wiki covers

- [Architecture](Architecture) — components, data flow, and the key code paths.
- [Deployment and Operations](Deployment-and-Operations) — running the stack with Docker Compose, configuration, migrations, health checks, and backups.
- [Development](Development) — local setup, tests, and repo layout.
- [API Reference](API-Reference) — route groups and where to find the live OpenAPI schema.
- [Testing and QA](Testing-and-QA) — automated coverage and end-to-end verification notes.
- [Troubleshooting](Troubleshooting) — real failure modes and fixes.
- [Roadmap](Roadmap) — open work items.

## Project status (source of truth: repo)

- Backend: FastAPI + SQLAlchemy (`backend/app/`), with Alembic migrations under `backend/migrations/`.
- Web: React + Vite + PWA (`web/`), including barcode scanning and pantry-label generation.
- Workers: Celery + Redis for async capture analysis and scheduled retention (`backend/app/workers/`).
- Firmware: ESP32-CAM (PlatformIO/Arduino) capture/upload firmware (`firmware/`).

For the canonical README and quick-start commands, see the repository root `README.md`.
