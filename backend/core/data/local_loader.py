import os
import re
from datetime import datetime
from typing import List, Optional
from core.types import Candle

HISTORIC_DIR = os.environ.get("HISTORIC_DIR", "/Users/hicham/Desktop/engine/historic")

FILENAME_PATTERN = re.compile(r'^([A-Z]+)-1m-(\d{4})-(\d{2})\.csv$', re.IGNORECASE)


def get_available_files() -> List[dict]:
    """Get list of available candle files in historic directory."""
    if not os.path.exists(HISTORIC_DIR):
        return []
    
    files = []
    for filename in os.listdir(HISTORIC_DIR):
        match = FILENAME_PATTERN.match(filename)
        if match:
            filepath = os.path.join(HISTORIC_DIR, filename)
            stat = os.stat(filepath)
            files.append({
                "filename": filename,
                "symbol": match.group(1).upper(),
                "year": int(match.group(2)),
                "month": int(match.group(3)),
                "size": stat.st_size
            })
    
    files.sort(key=lambda x: (x["symbol"], x["year"], x["month"]))
    return files


def get_available_months(symbol: str = "BTCUSDT", year: int = 2026) -> tuple[int, int]:
    """Get available month range for a symbol/year."""
    files = get_available_files()
    
    months = []
    for f in files:
        if f["symbol"].upper() == symbol.upper() and f["year"] == year:
            months.append(f["month"])
    
    if not months:
        return 1, 12
    
    return min(months), max(months)


def parse_candle_line(line: str) -> Optional[Candle]:
    parts = line.strip().split(",")
    if len(parts) < 6:
        return None

    try:
        start_time_ns = int(parts[0])
        open_price = float(parts[1])
        high_price = float(parts[2])
        low_price = float(parts[3])
        close_price = float(parts[4])
        volume = float(parts[5])
    except (ValueError, IndexError):
        return None

    timestamp = datetime.fromtimestamp(start_time_ns / 1_000_000)

    return Candle(
        timestamp=timestamp,
        open=open_price,
        high=high_price,
        low=low_price,
        close=close_price,
        volume=volume,
    )


def load_local_candles(
    symbol: str = "BTCUSDT",
    timeframe: str = "1m",
    start_month: int = 1,
    end_month: int = 12,
    year: int = 2026,
) -> List[Candle]:
    candles: List[Candle] = []

    for month in range(end_month, start_month - 1, -1):
        month_str = str(month).zfill(2)
        filename = f"{symbol.upper()}-1m-{year}-{month_str}.csv"
        filepath = os.path.join(HISTORIC_DIR, filename)

        if not os.path.exists(filepath):
            continue

        with open(filepath, "r") as f:
            for line in f:
                if not line.strip():
                    continue
                candle = parse_candle_line(line)
                if candle:
                    candles.append(candle)

    candles.sort(key=lambda c: c.timestamp)

    return candles


def load_local_candles_by_date(
    symbol: str,
    start_date: str,
    end_date: str,
) -> List[Candle]:
    start = datetime.fromisoformat(start_date)
    end = datetime.fromisoformat(end_date)

    start_month = start.month
    end_month = end.month
    year = start.year

    all_candles = load_local_candles(symbol, "1m", start_month, end_month, year)

    filtered = [c for c in all_candles if start <= c.timestamp <= end]

    return filtered