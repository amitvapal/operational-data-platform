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

## Natural-language queries

`POST /api/query` translates a plain-English question into a single read-only
PostgreSQL `SELECT`, runs it inside a `SET TRANSACTION READ ONLY` transaction
that is always rolled back, and returns columns + rows + the generated SQL.
Requires `ANTHROPIC_API_KEY` in the environment.

```bash
curl -s -X POST http://localhost:8000/api/query \
  -H 'content-type: application/json' \
  -d '{"question": "Top 5 customers by total order value"}' | jq
```

### Example questions

Each of these exercises the cross-source unification — `customers` was
deduped on email by the ingest layer, so a single join surfaces behavior
spanning the CRM CSV, the orders API, and the tickets API.

- *"Top 5 customers by total order value."*
- *"Which customers have spent over $1000 but have at least one open ticket?"*
- *"How many open high-priority tickets are there per company?"*
- *"For each source, how many customers, orders, and tickets did it contribute?"*

The response shape is `{question, sql, columns, rows, error}`; `sql` is always
populated (even on failure) so the UI can show the user exactly what was run.

## Production-style run (single container + db)

```bash
docker compose up --build
# app on http://localhost:8000 — serves React at / and JSON at /api/*
```

Environment is read from `.env` (see `.env.example`): `DATABASE_URL`, `ANTHROPIC_API_KEY`.
