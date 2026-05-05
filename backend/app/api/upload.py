import os
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, UploadFile, File, HTTPException
from pydantic import BaseModel

from core.data.local_loader import HISTORIC_DIR, parse_candle_line

router = APIRouter(prefix="/replay", tags=["replay"])


class FileInfo(BaseModel):
    filename: str
    symbol: str
    year: int
    month: int
    rows: int
    date_range: Optional[dict] = None


class UploadResponse(BaseModel):
    success: bool
    message: str
    file_info: Optional[FileInfo] = None


FILENAME_PATTERN = re.compile(r'^([A-Z]+)-1m-(\d{4})-(\d{2})\.csv$', re.IGNORECASE)


@router.post("/upload", response_model=UploadResponse)
async def upload_candle_file(file: UploadFile = File(...)):
    """
    Upload a CSV file with candle data.
    
    Filename format: SYMBOL-1m-YEAR-MONTH.csv (e.g., BTCUSDT-1m-2026-01.csv)
    
    CSV format (comma-separated):
    start_time_ms,open,high,low,close,volume,...
    """
    filename = file.filename
    
    match = FILENAME_PATTERN.match(filename)
    if not match:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid filename format. Expected: SYMBOL-1m-YEAR-MONTH.csv (e.g., BTCUSDT-1m-2026-01.csv)"
        )
    
    symbol = match.group(1).upper()
    year = int(match.group(2))
    month = int(match.group(3))
    
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Invalid month (must be 01-12)")
    
    if year < 2000 or year > 2100:
        raise HTTPException(status_code=400, detail="Invalid year (must be 2000-2100)")
    
    dest_filename = f"{symbol}-1m-{year}-{month:02d}.csv"
    dest_path = os.path.join(HISTORIC_DIR, dest_filename)
    
    if os.path.exists(dest_path):
        raise HTTPException(
            status_code=409,
            detail=f"File {dest_filename} already exists. Delete it first if you want to replace."
        )
    
    content = await file.read()
    
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="File is empty")
    
    lines = content.decode('utf-8').split('\n')
    valid_rows = 0
    first_time = None
    last_time = None
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        candle = parse_candle_line(line)
        if candle:
            valid_rows += 1
            if first_time is None:
                first_time = candle.timestamp
            last_time = candle.timestamp
    
    if valid_rows < 1:
        raise HTTPException(status_code=400, detail="No valid candle data found in file")
    
    os.makedirs(HISTORIC_DIR, exist_ok=True)
    
    with open(dest_path, 'wb') as f:
        f.write(content)
    
    date_range = None
    if first_time and last_time:
        date_range = {
            "start": first_time.isoformat(),
            "end": last_time.isoformat()
        }
    
    return UploadResponse(
        success=True,
        message=f"Successfully uploaded {valid_rows} candles to {dest_filename}",
        file_info=FileInfo(
            filename=dest_filename,
            symbol=symbol,
            year=year,
            month=month,
            rows=valid_rows,
            date_range=date_range
        )
    )


@router.delete("/upload/{filename}")
async def delete_candle_file(filename: str) -> UploadResponse:
    """Delete a candle data file from historic folder."""
    
    match = FILENAME_PATTERN.match(filename)
    if not match:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid filename format. Expected: SYMBOL-1m-YEAR-MONTH.csv"
        )
    
    symbol = match.group(1).upper()
    year = int(match.group(2))
    month = int(match.group(3))
    
    dest_filename = f"{symbol}-1m-{year}-{month:02d}.csv"
    dest_path = os.path.join(HISTORIC_DIR, dest_filename)
    
    if not os.path.exists(dest_path):
        raise HTTPException(status_code=404, detail=f"File {dest_filename} not found")
    
    os.remove(dest_path)
    
    return UploadResponse(
        success=True,
        message=f"Successfully deleted {dest_filename}"
    )


@router.get("/files")
async def list_candle_files():
    """List all available candle data files."""
    if not os.path.exists(HISTORIC_DIR):
        return {"files": [], "count": 0}
    
    files = []
    for filename in os.listdir(HISTORIC_DIR):
        match = FILENAME_PATTERN.match(filename)
        if match:
            filepath = os.path.join(HISTORIC_DIR, filename)
            stat = os.stat(filepath)
            files.append({
                "filename": filename,
                "size": stat.st_size,
                "symbol": match.group(1).upper(),
                "year": int(match.group(2)),
                "month": int(match.group(3))
            })
    
    files.sort(key=lambda x: (x["symbol"], x["year"], x["month"]))
    
    return {"files": files, "count": len(files)}