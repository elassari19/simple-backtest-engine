"""Cross-exchange real-time Order Book cache.

This module provides:
- Distributed order book caching across multiple exchanges
- L1/L2 order book depth tracking
- Price level aggregation
- Thread-safe access with asyncio
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple
import logging

import numpy as np

logger = logging.getLogger(__name__)


class ExchangeId(Enum):
    """Supported exchange IDs."""
    BINANCE = "binance"
    COINBASE = "coinbase"
    KRKEN = "kraken"
    FTX = "ftx"
    KUCOIN = "kucoin"
    BYBIT = "bybit"
    OKX = "okx"


@dataclass
class PriceLevel:
    """Single price level in order book."""
    price: float
    quantity: float
    orders: int = 1
    
    @property
    def total_value(self) -> float:
        return self.price * self.quantity


@dataclass
class OrderBookSnapshot:
    """Full order book snapshot for a symbol on an exchange."""
    exchange: str
    symbol: str
    bids: List[PriceLevel]
    asks: List[PriceLevel]
    timestamp: datetime
    latency_ms: float = 0.0
    sequence: int = 0
    
    @property
    def spread(self) -> float:
        if not self.bids or not self.asks:
            return 0.0
        return self.asks[0].price - self.bids[0].price
    
    @property
    def spread_pct(self) -> float:
        if not self.bids or not self.asks:
            return 0.0
        mid = (self.asks[0].price + self.bids[0].price) / 2
        return self.spread / mid * 100 if mid > 0 else 0
    
    @property
    def mid_price(self) -> float:
        if not self.bids or not self.asks:
            return 0.0
        return (self.asks[0].price + self.bids[0].price) / 2
    
    @property
    def best_bid(self) -> Optional[PriceLevel]:
        return self.bids[0] if self.bids else None
    
    @property
    def best_ask(self) -> Optional[PriceLevel]:
        return self.asks[0] if self.asks else None
    
    def get_depth(self, levels: int = 10, side: str = "both") -> Dict:
        """Get order book depth at specified levels."""
        result = {}
        
        if side in ("both", "bid"):
            result["bids"] = [
                {"price": p.price, "quantity": p.quantity}
                for p in self.bids[:levels]
            ]
            result["bid_volume"] = sum(p.quantity for p in self.bids[:levels])
        
        if side in ("both", "ask"):
            result["asks"] = [
                {"price": p.price, "quantity": p.quantity}
                for p in self.asks[:levels]
            ]
            result["ask_volume"] = sum(p.quantity for p in self.asks[:levels])
        
        return result


@dataclass
class AggregatedBook:
    """Aggregated order book across multiple exchanges."""
    symbol: str
    aggregated_bids: List[PriceLevel]
    aggregated_asks: List[PriceLevel]
    sources: Dict[str, OrderBookSnapshot]
    timestamp: datetime
    
    @property
    def spread(self) -> float:
        if not self.aggregated_bids or not self.aggregated_asks:
            return 0.0
        return self.aggregated_asks[0].price - self.aggregated_bids[0].price
    
    @property
    def mid_price(self) -> float:
        if not self.aggregated_bids or not self.aggregated_asks:
            return 0.0
        return (self.aggregated_asks[0].price + self.aggregated_bids[0].price) / 2
    
    def get_best_exchange(self, side: str) -> Tuple[str, float]:
        """Get best price and source exchange."""
        if side == "buy":
            if not self.aggregated_asks:
                return "", 0.0
            return self.aggregated_asks[0].price, self.aggregated_asks[0].quantity
        else:
            if not self.aggregated_bids:
                return "", 0.0
            return self.aggregated_bids[0].price, self.aggregated_bids[0].quantity


class OrderBookCache:
    """Thread-safe order book cache with multi-exchange support."""
    
    def __init__(
        self,
        max_levels: int = 50,
        cache_ttl_seconds: float = 1.0,
        max_exchanges: int = 10,
    ):
        self.max_levels = max_levels
        self.cache_ttl = cache_ttl_seconds
        self.max_exchanges = max_exchanges
        
        self._books: Dict[str, Dict[str, OrderBookSnapshot]] = {}  # exchange -> symbol -> snapshot
        self._lock = asyncio.Lock()
        self._sequence = 0
        
        self._update_times: Dict[Tuple[str, str], float] = {}
        self._exchange_latency: Dict[str, List[float]] = {}
    
    async def update(
        self,
        exchange: str,
        symbol: str,
        bids: List[Tuple[float, float]],
        asks: List[Tuple[float, float]],
    ) -> None:
        """Update order book for an exchange/symbol pair."""
        async with self._lock:
            self._sequence += 1
            
            if exchange not in self._books:
                self._books[exchange] = {}
            
            now = time.time()
            
            bid_levels = [
                PriceLevel(price=p, quantity=q)
                for p, q in sorted(bids, key=lambda x: x[0], reverse=True)[:self.max_levels]
            ]
            
            ask_levels = [
                PriceLevel(price=p, quantity=q)
                for p, q in sorted(asks, key=lambda x: x[0])[:self.max_levels]
            ]
            
            snapshot = OrderBookSnapshot(
                exchange=exchange,
                symbol=symbol,
                bids=bid_levels,
                asks=ask_levels,
                timestamp=datetime.utcnow(),
                sequence=self._sequence,
            )
            
            self._books[exchange][symbol] = snapshot
            self._update_times[(exchange, symbol)] = now
    
    async def get_snapshot(
        self,
        exchange: str,
        symbol: str,
    ) -> Optional[OrderBookSnapshot]:
        """Get current order book snapshot for an exchange."""
        async with self._lock:
            book = self._books.get(exchange, {})
            return book.get(symbol)
    
    async def get_all_snapshots(
        self,
        symbol: str,
    ) -> Dict[str, OrderBookSnapshot]:
        """Get all exchange snapshots for a symbol."""
        async with self._lock:
            return {
                exchange: book.get(symbol, OrderBookSnapshot(
                    exchange=exchange,
                    symbol=symbol,
                    bids=[],
                    asks=[],
                    timestamp=datetime.utcnow(),
                ))
                for exchange, book in self._books.items()
                if symbol in book
            }
    
    async def get_aggregated_book(
        self,
        symbol: str,
        aggregation_mode: str = "best_price",
    ) -> Optional[AggregatedBook]:
        """Get aggregated order book across all exchanges."""
        async with self._lock:
            snapshots = await self.get_all_snapshots(symbol)
            
            if not snapshots:
                return None
            
            all_bids: List[Tuple[float, float]] = []
            all_asks: List[Tuple[float, float]] = []
            
            for exchange, snapshot in snapshots.items():
                for level in snapshot.bids:
                    all_bids.append((level.price, level.quantity))
                for level in snapshot.asks:
                    all_asks.append((level.price, level.quantity))
            
            if aggregation_mode == "best_price":
                all_bids = sorted(all_bids, key=lambda x: x[0], reverse=True)[:self.max_levels]
                all_asks = sorted(all_asks, key=lambda x: x[0])[:self.max_levels]
            elif aggregation_mode == "volume_weighted":
                price_ranges = {}
                for price, qty in all_bids + all_asks:
                    bucket = round(price, 2)
                    price_ranges[bucket] = price_ranges.get(bucket, 0) + qty
                all_bids = sorted(
                    [(p, q) for p, q in price_ranges.items() if p > 0 for q in [price_ranges[p]]],
                    reverse=True
                )[:self.max_levels]
                all_asks = sorted(
                    [(p, q) for p, q in price_ranges.items() if p > 0 for q in [price_ranges[p]]],
                )[:self.max_levels]
            
            agg_bids = [PriceLevel(price=p, quantity=q) for p, q in all_bids]
            agg_asks = [PriceLevel(price=p, quantity=q) for p, q in all_asks]
            
            return AggregatedBook(
                symbol=symbol,
                aggregated_bids=agg_bids,
                aggregated_asks=agg_asks,
                sources=snapshots,
                timestamp=datetime.utcnow(),
            )
    
    async def get_best_price(
        self,
        symbol: str,
        side: str,
        amount: float = 0,
    ) -> Optional[Tuple[str, float, float]]:
        """Get best price across all exchanges.
        
        Returns: (exchange, price, quantity)
        """
        snapshots = await self.get_all_snapshots(symbol)
        
        if not snapshots:
            return None
        
        best_exchange = None
        best_price = 0.0
        best_quantity = 0.0
        
        for exchange, snapshot in snapshots.items():
            if side == "buy":
                if not snapshot.asks:
                    continue
                price = snapshot.asks[0].price
                quantity = sum(l.quantity for l in snapshot.asks[:5])
                
                if best_exchange is None or price < best_price:
                    best_exchange = exchange
                    best_price = price
                    best_quantity = quantity
            else:
                if not snapshot.bids:
                    continue
                price = snapshot.bids[0].price
                quantity = sum(l.quantity for l in snapshot.bids[:5])
                
                if best_exchange is None or price > best_price:
                    best_exchange = exchange
                    best_price = price
                    best_quantity = quantity
        
        if best_exchange:
            return best_exchange, best_price, best_quantity
        
        return None
    
    async def get_total_depth(
        self,
        symbol: str,
        levels: int = 10,
    ) -> Dict[str, float]:
        """Get total depth across all exchanges."""
        snapshots = await self.get_all_snapshots(symbol)
        
        total_bid_vol = 0.0
        total_ask_vol = 0.0
        
        for snapshot in snapshots.values():
            total_bid_vol += sum(l.quantity for l in snapshot.bids[:levels])
            total_ask_vol += sum(l.quantity for l in snapshot.asks[:levels])
        
        return {
            "total_bid_volume": total_bid_vol,
            "total_ask_volume": total_ask_vol,
            "num_exchanges": len(snapshots),
        }
    
    async def is_stale(self, exchange: str, symbol: str) -> bool:
        """Check if order book data is stale."""
        key = (exchange, symbol)
        last_update = self._update_times.get(key, 0)
        return (time.time() - last_update) > self.cache_ttl
    
    async def get_exchange_latency(self, exchange: str) -> Optional[float]:
        """Get average latency for an exchange in milliseconds."""
        latencies = self._exchange_latency.get(exchange, [])
        if not latencies:
            return None
        return sum(latencies) / len(latencies)
    
    def clear(self) -> None:
        """Clear all cached order books."""
        self._books.clear()
        self._update_times.clear()
        self._sequence = 0


class OrderBookWebSocket:
    """WebSocket client for real-time order book streaming."""
    
    def __init__(
        self,
        cache: OrderBookCache,
        exchange: str,
        symbols: List[str],
    ):
        self.cache = cache
        self.exchange = exchange
        self.symbols = symbols
        self._running = False
        self._tasks: List[asyncio.Task] = []
    
    async def start(self) -> None:
        """Start WebSocket connections."""
        self._running = True
        
        for symbol in self.symbols:
            task = asyncio.create_task(self._stream_symbol(symbol))
            self._tasks.append(task)
    
    async def stop(self) -> None:
        """Stop WebSocket connections."""
        self._running = False
        
        for task in self._tasks:
            task.cancel()
        
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
    
    async def _stream_symbol(self, symbol: str) -> None:
        """Stream order book for a single symbol."""
        pass


_orderbook_cache: Optional[OrderBookCache] = None


def get_orderbook_cache() -> OrderBookCache:
    """Get global order book cache instance."""
    global _orderbook_cache
    if _orderbook_cache is None:
        _orderbook_cache = OrderBookCache()
    return _orderbook_cache