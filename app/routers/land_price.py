"""FastAPI router for Land Price — CSV ingest and queries."""
import os
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query

from app.dependencies import get_land_price_repository
from app.repositories.land_price_repository import LandPriceRepository
from app.schemas.land_price import IngestLandPriceResponse, LandPriceRecord
from app.services.land_price_parser import parse_csv
from app.core.logger import logger

router = APIRouter(prefix="/land-price", tags=["Land Price"])


def _save_temp_file(file: UploadFile, content: bytes) -> str:
    suffix = Path(file.filename).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(content)
        return tmp.name


def _remove_temp_file(path: str) -> None:
    try:
        os.unlink(path)
    except Exception:
        pass


@router.post("/ingest", response_model=IngestLandPriceResponse)
async def ingest_land_price_csv(
    file: UploadFile = File(..., description="CSV file matching Real_estate_prices_Final.csv format"),
    repo: LandPriceRepository = Depends(get_land_price_repository),
) -> IngestLandPriceResponse:
    """Upload CSV → parse → bulk insert to MongoDB."""
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported")

    tmp_path: Optional[str] = None
    try:
        content = await file.read()
        tmp_path = _save_temp_file(file, content)

        records = parse_csv(tmp_path)
        total_parsed = len(records)

        inserted = repo.bulk_insert(records)
        total_skipped = total_parsed - inserted  # includes duplicates skipped by ordered=False

        return IngestLandPriceResponse(
            status="success",
            filename=file.filename,
            total_parsed=total_parsed,
            total_skipped=total_skipped,
            total_inserted=inserted,
        )
    except Exception as e:
        logger.error(f"Error ingesting land price CSV: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if tmp_path:
            _remove_temp_file(tmp_path)


@router.get("/records", response_model=list[LandPriceRecord])
def list_land_price_records(
    province: Optional[str] = Query(None, description="Filter by province"),
    ward: Optional[str] = Query(None, description="Filter by ward name"),
    street_name: Optional[str] = Query(None, description="Filter by street name (partial, case-insensitive)"),
    segment_from: Optional[str] = Query(None, description="Filter by segment start"),
    segment_to: Optional[str] = Query(None, description="Filter by segment end"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=1000),
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return repo.search(
        province=province,
        ward=ward,
        street_name=street_name,
        segment_from=segment_from,
        segment_to=segment_to,
        skip=skip,
        limit=limit,
    )


@router.get("/records/{record_id}", response_model=LandPriceRecord)
def get_land_price_record(
    record_id: str,
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    record = repo.get(record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Land price record not found")
    return record


@router.get("/stats")
def get_land_price_stats(
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return {
        "total_records": repo.count(),
        "by_province": repo.count_by_province(),
    }


@router.get("/distinct/provinces")
def distinct_provinces(
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return repo.distinct_provinces()


@router.get("/distinct/wards")
def distinct_wards(
    province: Optional[str] = Query(None, description="Filter by province"),
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return repo.distinct_wards(province=province)


@router.get("/distinct/streets")
def distinct_streets(
    province: Optional[str] = Query(None, description="Filter by province"),
    ward: Optional[str] = Query(None, description="Filter by ward"),
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return repo.distinct_streets(province=province, ward=ward)


@router.get("/distinct/segments")
def distinct_segments(
    province: Optional[str] = Query(None, description="Filter by province"),
    ward: Optional[str] = Query(None, description="Filter by ward"),
    street_name: Optional[str] = Query(None, description="Filter by street name"),
    repo: LandPriceRepository = Depends(get_land_price_repository),
):
    return repo.distinct_segments(province=province, ward=ward, street_name=street_name)
