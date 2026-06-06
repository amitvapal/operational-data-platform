# Operational Data Platform

FastAPI + React skeleton served as a single Docker container; Postgres alongside via Compose.

## Layout

- `backend/` — FastAPI app (`app.main:app`); JSON API under `/api/*`, SPA served from `app/static/`.
- `frontend/` — Vite + React (JS). Dev server proxies `/api` to `localhost:8000`.
- `Dockerfile` — multi-stage build: Node builds the SPA, Python image runs Uvicorn and serves the built bundle.
- `docker-compose.yml` — `db` (postgres:16) + `app` (this Dockerfile).

## Local dev (two processes)

```bash
# 1. Postgres
docker compose up -d db

# 2. Backend (in one terminal)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 3. Frontend (in another terminal)
cd frontend
npm install
npm run dev   # http://localhost:5173, /api proxied to :8000
```

Health check: `curl http://localhost:8000/api/health` → `{"status":"ok"}`.

## Seed sample data

The bundled CRM export (`backend/app/seed/customers.csv`, ~40 customers) is
ingested as the **CRM Export** source via the `crm_export` mapping:

```bash
# from backend/, with the venv active and Postgres reachable
python -m app.seed.seed
```

Or hit the endpoint directly:

```bash
curl -F mapping_name=crm_export \
     -F file=@backend/app/seed/customers.csv \
     http://localhost:8000/api/ingest/csv
```

Then inspect:

```bash
curl http://localhost:8000/api/sources
curl http://localhost:8000/api/stats
```

## Data model

Canonical tables (see `backend/app/models.py`):

- `sources` — registry row per ingested source (`csv` | `rest`).
- `customers` — deduped by case-insensitive `email`; the unification key.
- `orders`, `tickets` — link to `customers` via the resolver in
  `backend/app/ingest/resolve.py`.
- `ingestion_runs` — one row per ingest, with read/written/matched/created
  counts and status.

Source → canonical field mappings live in `backend/app/ingest/mapping.py`.
Add a new mapping there to onboard a new source.

## Production-style run (single container + db)

```bash
docker compose up --build
# app on http://localhost:8000 — serves React at / and JSON at /api/*
```

Environment is read from `.env` (see `.env.example`): `DATABASE_URL`, `ANTHROPIC_API_KEY`.
