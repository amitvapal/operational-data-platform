from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Importing models registers tables on Base.metadata so create_all sees them.
from . import models  # noqa: F401
from .db import Base, engine
from .mock.router import router as mock_router
from .routers import health, ingest, insights, query, sources, stats


@asynccontextmanager
async def lifespan(app: FastAPI):
    # No Alembic yet — just create tables on startup. Fine for a skeleton;
    # swap in migrations once the schema starts changing under live data.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Operational Data Platform", lifespan=lifespan)

# All JSON API routes live under /api/*. Mount routers here BEFORE the SPA
# catch-all so /api/* always wins over the index.html fallback.
api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(ingest.router)
api_router.include_router(sources.router)
api_router.include_router(stats.router)
api_router.include_router(query.router)
api_router.include_router(insights.router)
# Mock "external" REST sources — same /api/* prefix so they share the SPA
# fallback rules. Real external APIs would replace these endpoints.
api_router.include_router(mock_router)
app.include_router(api_router)

# Built React app lives in backend/app/static (populated by the Docker build
# or a local `npm run build && cp -r dist ../backend/app/static`).
STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(exist_ok=True)
INDEX_FILE = STATIC_DIR / "index.html"

# /assets, /vite.svg, etc. — Vite emits hashed asset paths under /assets.
assets_dir = STATIC_DIR / "assets"
if assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa_catch_all(full_path: str):
    """Serve index.html for any non-/api path so React Router handles routing.

    /api/* is matched earlier by the APIRouter above, so this only fires for
    SPA routes and unknown paths.
    """
    # Try a real static file first (favicon, manifest, etc.).
    if full_path:
        candidate = STATIC_DIR / full_path
        if candidate.is_file():
            return FileResponse(candidate)
    if INDEX_FILE.is_file():
        return FileResponse(INDEX_FILE)
    return {"detail": "frontend not built"}
