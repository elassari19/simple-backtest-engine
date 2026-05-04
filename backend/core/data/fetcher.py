"""Historical Data Fetcher - CCXT data fetching with count-based pagination."""

import asyncio
from datetime import datetime, timedelta
from typing import AsyncGenerator, Optional

import ccxt

from core.types import Candle, TimeFrame


class DataFetchError(Exception):
    """Raised when data fetching fails after all retries."""
    pass


class HistoricalDataFetcher:
    """Fetches historical OHLCV data from exchanges using count-based pagination.
    
    Uses a fixed candle count per request (default 1000) to respect exchange limits.
    Automatically paginates backward/forward through the date range.
    """

    DEFAULT_LIMIT = 1000

    def __init__(
        self,
        exchange_id: str = "binance",
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        testnet: bool = True,
        max_retries: int = 3,
        base_delay: float = 1.0,
        limit: int = DEFAULT_LIMIT,
    ):
        self.exchange_id = exchange_id
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.limit = limit
        self._exchange: Optional[ccxt.Exchange] = None

    async def _get_exchange(self) -> ccxt.Exchange:
        if self._exchange is not None:
            return self._exchange

        exchange_class = getattr(ccxt, self.exchange_id)
        config = {"enableRateLimit": True}
        
        if self.testnet and hasattr(exchange_class, "testnet"):
            config["testnet"] = True
        
        if self.api_key and self.api_secret:
            config["apiKey"] = self.api_key
            config["secret"] = self.api_secret

        self._exchange = exchange_class(config)
        return self._exchange

    async def _fetch_with_retry(
        self,
        symbol: str,
        timeframe: str,
        since_ms: Optional[int] = None,
        limit: Optional[int] = None,
        end_time_ms: Optional[int] = None,
    ) -> list[list]:
        """Fetch data with exponential backoff retry.
        
        Args:
            symbol: Trading pair symbol (e.g., 'BTC/USDT')
            timeframe: Timeframe string (e.g., '1h', '1d')
            since_ms: Start time in milliseconds (fetch candles FROM this time)
            limit: Max candles to fetch per request
            end_time_ms: End time in milliseconds (fetch candles BEFORE this time)
        """
        exchange = await self._get_exchange()

        for attempt in range(self.max_retries):
            try:
                params = {}
                if end_time_ms is not None:
                    params["endTime"] = end_time_ms

                ohlcv = await exchange.fetch_ohlcv(
                    symbol,
                    timeframe,
                    since=since_ms,
                    limit=limit,
                    params=params,
                )
                return ohlcv

            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise DataFetchError(
                        f"Failed to fetch {symbol} after {self.max_retries} attempts: {e}"
                    )

                delay = self.base_delay * (2 ** attempt)
                await asyncio.sleep(delay)

        return []

    async def fetch_chunks(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> AsyncGenerator[tuple[datetime, datetime, list[Candle]], None]:
        """Async generator that yields chunks of historical data using count-based pagination.
        
        Each chunk contains up to `self.limit` candles. Pagination works by using the
        timestamp of the last candle in each batch as the `since` for the next batch.
        
        Yields:
            Tuple of (chunk_start, chunk_end, candles) for each chunk
        """
        ccxt_timeframe = timeframe.value
        since_ms = int(start.timestamp() * 1000)
        end_ms = int(end.timestamp() * 1000)
        if end.hour == 0 and end.minute == 0 and end.second == 0:
            end_ms += int(timedelta(days=1).total_seconds() * 1000)

        while since_ms < end_ms:
            raw_ohlcv = await self._fetch_with_retry(
                symbol,
                ccxt_timeframe,
                since_ms=since_ms,
                limit=self.limit,
                end_time_ms=end_ms,
            )

            if not raw_ohlcv:
                break

            candles = [
                Candle(
                    timestamp=datetime.fromtimestamp(c[0] / 1000),
                    open=c[1],
                    high=c[2],
                    low=c[3],
                    close=c[4],
                    volume=c[5],
                )
                for c in raw_ohlcv
            ]

            chunk_start = candles[0].timestamp
            chunk_end = candles[-1].timestamp
            yield chunk_start, chunk_end, candles

            since_ms = int(chunk_end.timestamp() * 1000) + 1

    async def fetch_all(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> list[Candle]:
        """Fetch all historical data (non-generator version).
        
        Convenience method for cases where lazy loading is not needed.
        """
        all_candles = []
        async for _, _, candles in self.fetch_chunks(symbol, timeframe, start, end):
            all_candles.extend(candles)

        return sorted(all_candles, key=lambda c: c.timestamp)

    async def fetch_single_chunk(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> list[Candle]:
        """Fetch a single chunk of data.
        
        Convenience method for fetching one batch of candles.
        """
        async for _, _, candles in self.fetch_chunks(symbol, timeframe, start, end):
            return candles
        return []