from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..db import get_db
from ..ingest.csv_loader import ingest_csv
from ..ingest.mapping import MAPPINGS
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
        run = ingest_csv(db, contents, mapping_name)
    except Exception as e:
        # The loader has already recorded the failed IngestionRun; surface the
        # error message to the client.
        raise HTTPException(400, f"ingest failed: {e}") from e
    return run
