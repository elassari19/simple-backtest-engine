"""Markets router - API endpoints for exchange and symbol listing."""

import logging
from fastapi import APIRouter, Query
from typing import Optional

from app.api.markets import (
    get_available_exchanges,
    fetch_symbols,
    fetch_ticker,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/markets", tags=["markets"])


@router.get("/exchanges")
async def list_exchanges():
    """Get list of available exchanges."""
    exchanges = get_available_exchanges()
    return {
        "exchanges": [
            {
                "id": e.exchange_id,
                "name": e.name,
                "color": e.color,
            }
            for e in exchanges
        ]
    }


@router.get("/symbols")
async def list_symbols(
    exchange: str = Query(..., description="Exchange ID (e.g., binance, bybit)"),
    search: Optional[str] = Query(None, description="Filter symbols by search term"),
):
    """Get list of symbols for an exchange."""
    import asyncio

    logger.info(f"API called: exchange={exchange}, search={search}")
    symbols = await fetch_symbols(exchange)
    logger.info(f"Got {len(symbols)} symbols from fetch_symbols")

    if search:
        search_lower = search.lower()
        symbols = [
            s
            for s in symbols
            if search_lower in s.symbol.lower()
            or search_lower in s.base.lower()
            or search_lower in s.quote.lower()
        ]
    else:
        # Only limit when no search
        symbols = symbols[:20]

    result = {
        "exchange": exchange,
        "count": len(symbols),
        "symbols": [s.to_dict() for s in symbols],
    }
    logger.info(f"Returning {len(result['symbols'])} symbols")
    return result


@router.get("/ticker")
async def get_ticker(
    exchange: str = Query(..., description="Exchange ID"),
    symbol: str = Query(..., description="Symbol (e.g., BTC/USDT)"),
):
    """Get ticker data for a specific symbol."""
    ticker_info = await fetch_ticker(exchange, symbol)

    if ticker_info is None:
        return {"error": "Failed to fetch ticker"}

    return {"ticker": ticker_info.to_dict()}