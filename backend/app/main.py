from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .routers import health

app = FastAPI(title="Operational Data Platform")

# All JSON API routes live under /api/*. Mount routers here BEFORE the SPA
# catch-all so /api/* always wins over the index.html fallback.
api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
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
