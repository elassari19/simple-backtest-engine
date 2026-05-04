"""Historical Data Fetcher - CCXT data fetching with chunking and retry logic."""

import asyncio
from datetime import datetime, timedelta
from typing import AsyncGenerator, Optional

import ccxt

from core.types import Candle, TimeFrame


class DataFetchError(Exception):
    """Raised when data fetching fails after all retries."""
    pass


class HistoricalDataFetcher:
    """Fetches historical OHLCV data from exchanges in chunks.
    
    Timeframes < 4h: fetch by week
    Timeframes >= 4h: fetch by month
    
    Supports async generator pattern for lazy loading during replay.
    """

    CHUNK_THRESHOLD = TimeFrame.H4

    def __init__(
        self,
        exchange_id: str = "binance",
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        testnet: bool = True,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ):
        self.exchange_id = exchange_id
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.max_retries = max_retries
        self.base_delay = base_delay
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

    def get_chunk_size(self, timeframe: TimeFrame) -> str:
        """Determine chunk size based on timeframe.
        
        Returns:
            "week" for timeframes < 4h
            "month" for timeframes >= 4h
        """
        timeframes_below_4h = {
            TimeFrame.M1,
            TimeFrame.M5,
            TimeFrame.M15,
            TimeFrame.M30,
            TimeFrame.H1,
        }
        if timeframe in timeframes_below_4h:
            return "week"
        return "month"

    def _calculate_chunk_boundaries(
        self,
        start: datetime,
        end: datetime,
        chunk_size: str,
    ) -> list[tuple[datetime, datetime]]:
        """Calculate start/end boundaries for each chunk."""
        chunks = []
        current = start

        while current < end:
            if chunk_size == "week":
                chunk_end = current + timedelta(days=7)
            else:
                if current.month == 12:
                    chunk_end = datetime(current.year + 1, 1, 1)
                else:
                    chunk_end = datetime(current.year, current.month + 1, 1)

            chunk_end = min(chunk_end, end)
            chunks.append((current, chunk_end))
            current = chunk_end

        return chunks

    async def _fetch_with_retry(
        self,
        symbol: str,
        timeframe: str,
        since_ms: int,
        until_ms: int,
    ) -> list[list]:
        """Fetch data with exponential backoff retry."""
        exchange = await self._get_exchange()

        for attempt in range(self.max_retries):
            try:
                ohlcv = await exchange.fetch_ohlcv(
                    symbol,
                    timeframe,
                    since=since_ms,
                    until=until_ms,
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
        """Async generator that yields chunks of historical data.
        
        Yields:
            Tuple of (chunk_start, chunk_end, candles) for each chunk
            
        Caller handles:
            - When to call next chunk (e.g., when replay reaches end of current chunk)
            - Appending candles to replay session
        """
        chunk_size = self.get_chunk_size(timeframe)
        ccxt_timeframe = timeframe.value

        boundaries = self._calculate_chunk_boundaries(start, end, chunk_size)

        for chunk_start, chunk_end in boundaries:
            since_ms = int(chunk_start.timestamp() * 1000)
            until_ms = int(chunk_end.timestamp() * 1000)

            raw_ohlcv = await self._fetch_with_retry(
                symbol, ccxt_timeframe, since_ms, until_ms
            )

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

            yield chunk_start, chunk_end, candles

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
        
        Convenience method for fetching one week's/month's data.
        """
        async for _, _, candles in self.fetch_chunks(symbol, timeframe, start, end):
            return candles
        return []