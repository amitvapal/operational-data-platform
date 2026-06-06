from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..ingest.csv_loader import ingest_csv
from ..ingest.mapping import MAPPINGS, CanonicalEntity
from ..ingest.rest_loader import ingest_rest
from ..schemas import IngestionRunOut

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("/csv", response_model=IngestionRunOut)
async def post_ingest_csv(
    mapping_name: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if mapping_name not in MAPPINGS:
        raise HTTPException(
            400,
            f"unknown mapping_name {mapping_name!r}; known: {sorted(MAPPINGS)}",
        )
    contents = await file.read()
    try:
        summary = ingest_csv(db, contents, mapping_name)
    except Exception as e:
        # The loader has already recorded the failed IngestionRun; surface
        # the error message to the client.
        raise HTTPException(400, f"ingest failed: {e}") from e
    return summary


class IngestRestBody(BaseModel):
    source_name: str
    path: str
    mapping_name: str
    entity: CanonicalEntity
    # Defaults to this app's own URL — the mock endpoints live here and a
    # real external API can be swapped in by passing an explicit base_url.
    base_url: str | None = None


@router.post("/rest", response_model=IngestionRunOut)
async def post_ingest_rest(
    body: IngestRestBody,
    request: Request,
    db: Session = Depends(get_db),
):
    if body.mapping_name not in MAPPINGS:
        raise HTTPException(
            400,
            f"unknown mapping_name {body.mapping_name!r}; known: {sorted(MAPPINGS)}",
        )
    # request.base_url is e.g. "http://localhost:8000/" — strip the trailing
    # slash so it composes cleanly with path = "/api/mock/orders".
    base_url = body.base_url or str(request.base_url).rstrip("/")
    try:
        summary = await ingest_rest(
            db,
            base_url=base_url,
            path=body.path,
            mapping_name=body.mapping_name,
            entity=body.entity,
            source_name=body.source_name,
        )
    except Exception as e:
        raise HTTPException(400, f"ingest failed: {e}") from e
    return summary
