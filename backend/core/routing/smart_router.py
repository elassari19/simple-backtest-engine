"""Smart Routing Scoring Algorithm.

This module implements:
- Multi-factor routing scoring (Liquidity, Fees, Latency, Slippage)
- Route optimization and selection
- Real-time route monitoring
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


class RouteMetric(Enum):
    """Routing metric types."""
    LIQUIDITY = "liquidity"
    FEE = "fee"
    LATENCY = "latency"
    SLIPPAGE = "slippage"
    SPREAD = "spread"


@dataclass
class ExchangeFees:
    """Fee structure for an exchange."""
    maker_fee: float = 0.001
    taker_fee: float = 0.001
    withdrawal_fee: float = 0.0
    deposit_fee: float = 0.0
    
    @property
    def effective_fee(self) -> float:
        return (self.maker_fee + self.taker_fee) / 2


@dataclass
class ExchangeLatency:
    """Latency metrics for an exchange."""
    avg_latency_ms: float = 0.0
    p50_latency_ms: float = 0.0
    p99_latency_ms: float = 0.0
    last_measurement: datetime = field(default_factory=datetime.utcnow)
    
    @property
    def is_stale(self) -> bool:
        return datetime.utcnow() - self.last_measurement > timedelta(seconds=30)


@dataclass
class RouteScore:
    """Composite score for a routing option."""
    exchange: str
    symbol: str
    side: str
    
    liquidity_score: float = 0.0
    fee_score: float = 0.0
    latency_score: float = 0.0
    slippage_score: float = 0.0
    spread_score: float = 0.0
    
    total_score: float = 0.0
    
    best_bid: float = 0.0
    best_ask: float = 0.0
    available_quantity: float = 0.0
    estimated_fee: float = 0.0
    estimated_slippage: float = 0.0
    
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    @property
    def best_price(self) -> float:
        return self.best_ask if self.side == "buy" else self.best_bid
    
    @property
    def is_viable(self) -> bool:
        return self.available_quantity > 0 and self.total_score > 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "exchange": self.exchange,
            "symbol": self.symbol,
            "side": self.side,
            "liquidity_score": self.liquidity_score,
            "fee_score": self.fee_score,
            "latency_score": self.latency_score,
            "slippage_score": self.slippage_score,
            "spread_score": self.spread_score,
            "total_score": self.total_score,
            "best_price": self.best_price,
            "available_quantity": self.available_quantity,
            "estimated_fee": self.estimated_fee,
            "estimated_slippage": self.estimated_slippage,
        }


@dataclass
class RouterConfig:
    """Configuration for smart routing."""
    weights: Dict[RouteMetric, float] = field(default_factory=lambda: {
        RouteMetric.LIQUIDITY: 0.35,
        RouteMetric.FEE: 0.25,
        RouteMetric.LATENCY: 0.15,
        RouteMetric.SLIPPAGE: 0.15,
        RouteMetric.SPREAD: 0.10,
    })
    
    min_liquidity_factor: float = 0.5
    max_slippage_bps: float = 50.0
    max_latency_ms: float = 500.0
    min_score_threshold: float = 0.3
    
    enable_smart_order_routing: bool = True
    max_routes_per_order: int = 3
    
    def validate(self) -> bool:
        total = sum(self.weights.values())
        return abs(total - 1.0) < 0.01


EXCHANGE_FEE_MAP: Dict[str, ExchangeFees] = {
    "binance": ExchangeFees(maker_fee=0.001, taker_fee=0.001),
    "coinbase": ExchangeFees(maker_fee=0.0, taker_fee=0.006),
    "kraken": ExchangeFees(maker_fee=0.0016, taker_fee=0.0026),
    "kucoin": ExchangeFees(maker_fee=0.001, taker_fee=0.001),
    "bybit": ExchangeFees(maker_fee=0.001, taker_fee=0.001),
    "okx": ExchangeFees(maker_fee=0.0008, taker_fee=0.001),
    "ftx": ExchangeFees(maker_fee=0.0002, taker_fee=0.0007),
}


class SmartRouter:
    """Smart routing engine with multi-factor scoring.
    
    Features:
    - Real-time route scoring across exchanges
    - Liquidity, fee, latency, slippage optimization
    - Smart order routing (splitting across routes)
    - Route monitoring and adaptation
    """
    
    def __init__(
        self,
        config: Optional[RouterConfig] = None,
        orderbook_cache: Optional[Any] = None,
    ):
        self.config = config or RouterConfig()
        self.orderbook_cache = orderbook_cache
        
        self._latency_tracker: Dict[str, ExchangeLatency] = {}
        self._historical_slippage: Dict[str, List[float]] = {}
        self._route_history: List[Dict[str, Any]] = []
    
    def _get_exchange_fees(self, exchange: str) -> ExchangeFees:
        """Get fee structure for exchange."""
        return EXCHANGE_FEE_MAP.get(exchange, ExchangeFees())
    
    def _get_exchange_latency(self, exchange: str) -> ExchangeLatency:
        """Get latency metrics for exchange."""
        return self._latency_tracker.get(
            exchange,
            ExchangeLatency(),
        )
    
    async def score_routes(
        self,
        symbol: str,
        side: str,
        amount: float,
    ) -> List[RouteScore]:
        """Score all available routes for an order.
        
        Args:
            symbol: Trading pair (e.g., "BTC/USDT")
            side: "buy" or "sell"
            amount: Order quantity
            
        Returns:
            List of RouteScore objects sorted by total_score
        """
        if self.orderbook_cache is None:
            from .orderbook_cache import get_orderbook_cache
            self.orderbook_cache = get_orderbook_cache()
        
        snapshots = await self.orderbook_cache.get_all_snapshots(symbol)
        
        routes = []
        
        for exchange, snapshot in snapshots.items():
            score = await self._calculate_route_score(
                exchange=exchange,
                snapshot=snapshot,
                side=side,
                amount=amount,
            )
            routes.append(score)
        
        routes.sort(key=lambda x: x.total_score, reverse=True)
        
        self._route_history.append({
            "timestamp": datetime.utcnow().isoformat(),
            "symbol": symbol,
            "side": side,
            "amount": amount,
            "routes": [r.to_dict() for r in routes[:3]],
        })
        
        return routes
    
    async def _calculate_route_score(
        self,
        exchange: str,
        snapshot: Any,
        side: str,
        amount: float,
    ) -> RouteScore:
        """Calculate composite score for a single route."""
        fees = self._get_exchange_fees(exchange)
        latency = self._get_exchange_latency(exchange)
        
        best_price = snapshot.best_ask.price if side == "buy" else snapshot.best_bid.price
        available_qty = sum(l.quantity for l in (snapshot.bids[:10] if side == "sell" else snapshot.asks[:10]))
        
        liquidity_score = self._calculate_liquidity_score(
            available_qty=available_qty,
            order_amount=amount,
            prices=[l.price for l in (snapshot.bids[:10] if side == "sell" else snapshot.asks[:10])],
            order_side=side,
        )
        
        fee_score = self._calculate_fee_score(fees, side)
        
        latency_score = self._calculate_latency_score(latency)
        
        slippage_score = self._calculate_slippage_score(
            exchange=exchange,
            amount=amount,
            available_qty=available_qty,
            best_price=best_price,
            side=side,
        )
        
        spread_score = self._calculate_spread_score(snapshot.spread_pct)
        
        total_score = (
            self.config.weights[RouteMetric.LIQUIDITY] * liquidity_score
            + self.config.weights[RouteMetric.FEE] * fee_score
            + self.config.weights[RouteMetric.LATENCY] * latency_score
            + self.config.weights[RouteMetric.SLIPPAGE] * slippage_score
            + self.config.weights[RouteMetric.SPREAD] * spread_score
        )
        
        estimated_fee = amount * fees.taker_fee * best_price
        estimated_slippage = self._estimate_slippage(
            amount=amount,
            available_qty=available_qty,
            best_price=best_price,
            side=side,
        )
        
        return RouteScore(
            exchange=exchange,
            symbol=snapshot.symbol,
            side=side,
            liquidity_score=liquidity_score,
            fee_score=fee_score,
            latency_score=latency_score,
            slippage_score=slippage_score,
            spread_score=spread_score,
            total_score=total_score,
            best_bid=snapshot.best_bid.price if snapshot.best_bid else 0,
            best_ask=snapshot.best_ask.price if snapshot.best_ask else 0,
            available_quantity=available_qty,
            estimated_fee=estimated_fee,
            estimated_slippage=estimated_slippage,
        )
    
    def _calculate_liquidity_score(
        self,
        available_qty: float,
        order_amount: float,
        prices: List[float],
        order_side: str,
    ) -> float:
        """Calculate liquidity score (0-1)."""
        if available_qty <= 0:
            return 0.0
        
        coverage = min(available_qty / order_amount, 2.0)
        
        depth_imbalance = 0.5
        if len(prices) > 1:
            if order_side == "buy":
                depth_imbalance = (prices[0] - prices[-1]) / prices[0] if prices[0] > 0 else 0
            else:
                depth_imbalance = (prices[-1] - prices[0]) / prices[0] if prices[0] > 0 else 0
        
        score = min(coverage, 1.0) * 0.7 + min(abs(depth_imbalance) * 10, 0.3)
        
        return max(0, min(score, 1.0))
    
    def _calculate_fee_score(self, fees: ExchangeFees, side: str) -> float:
        """Calculate fee score (0-1, higher is better)."""
        base_fee = fees.taker_fee
        
        best_case_fee = 0.0001
        worst_case_fee = 0.01
        
        score = 1.0 - (base_fee - best_case_fee) / (worst_case_fee - best_case_fee)
        
        return max(0, min(score, 1.0))
    
    def _calculate_latency_score(self, latency: ExchangeLatency) -> float:
        """Calculate latency score (0-1, higher is better)."""
        if latency.avg_latency_ms <= 0:
            return 0.5
        
        if latency.is_stale:
            return 0.3
        
        best_latency = 50
        worst_latency = self.config.max_latency_ms
        
        score = 1.0 - (latency.avg_latency_ms - best_latency) / (worst_latency - best_latency)
        
        return max(0, min(score, 1.0))
    
    def _calculate_slippage_score(
        self,
        exchange: str,
        amount: float,
        available_qty: float,
        best_price: float,
        side: str,
    ) -> float:
        """Calculate slippage score based on historical data."""
        slippage = self._estimate_slippage(amount, available_qty, best_price, side)
        
        max_slippage = self.config.max_slippage_bps / 10000
        
        score = 1.0 - (slippage / max_slippage) if max_slippage > 0 else 0
        
        return max(0, min(score, 1.0))
    
    def _calculate_spread_score(self, spread_pct: float) -> float:
        """Calculate spread score (0-1, higher is better)."""
        best_spread = 0.01
        worst_spread = 0.5
        
        if spread_pct <= 0:
            return 0.5
        
        score = 1.0 - (spread_pct - best_spread) / (worst_spread - best_spread)
        
        return max(0, min(score, 1.0))
    
    def _estimate_slippage(
        self,
        amount: float,
        available_qty: float,
        best_price: float,
        side: str,
    ) -> float:
        """Estimate slippage for given amount."""
        if available_qty <= 0 or best_price <= 0:
            return 0.0
        
        depth_pct = amount / available_qty if available_qty > 0 else 1.0
        
        if depth_pct <= 0.1:
            return 0.0001
        elif depth_pct <= 0.25:
            return 0.0005
        elif depth_pct <= 0.5:
            return 0.001
        else:
            return 0.002 + (depth_pct - 0.5) * 0.005
    
    async def select_best_routes(
        self,
        symbol: str,
        side: str,
        amount: float,
    ) -> Tuple[List[RouteScore], Dict[str, float]]:
        """Select best routes for order execution with optional splitting.
        
        Returns:
            Tuple of (selected routes, allocation amounts)
        """
        routes = await self.score_routes(symbol, side, amount)
        
        viable_routes = [r for r in routes if r.is_viable and r.total_score >= self.config.min_score_threshold]
        
        if not viable_routes:
            return [], {}
        
        selected_routes = viable_routes[:self.config.max_routes_per_order]
        
        allocations = self._calculate_allocation(
            routes=selected_routes,
            total_amount=amount,
            side=side,
        )
        
        return selected_routes, allocations
    
    def _calculate_allocation(
        self,
        routes: List[RouteScore],
        total_amount: float,
        side: str,
    ) -> Dict[str, float]:
        """Calculate allocation across routes based on scores."""
        if not routes:
            return {}
        
        total_score = sum(r.total_score for r in routes)
        
        if total_score <= 0:
            equal_amount = total_amount / len(routes)
            return {r.exchange: equal_amount for r in routes}
        
        allocations = {}
        
        remaining_amount = total_amount
        remaining_score = total_score
        
        for i, route in enumerate(routes):
            if i == len(routes) - 1:
                allocations[route.exchange] = remaining_amount
            else:
                weight = route.total_score / total_score
                allocated = total_amount * weight
                allocations[route.exchange] = min(allocated, remaining_amount)
                remaining_amount -= allocated
        
        return allocations
    
    async def update_latency(self, exchange: str, latency_ms: float) -> None:
        """Update latency metrics for an exchange."""
        if exchange not in self._latency_tracker:
            self._latency_tracker[exchange] = ExchangeLatency()
        
        lat = self._latency_tracker[exchange]
        
        lat.avg_latency_ms = (lat.avg_latency_ms * 0.9 + latency_ms * 0.1)
        lat.last_measurement = datetime.utcnow()
    
    async def record_slippage(
        self,
        exchange: str,
        slippage_bps: float,
    ) -> None:
        """Record actual slippage for historical analysis."""
        if exchange not in self._historical_slippage:
            self._historical_slippage[exchange] = []
        
        self._historical_slippage[exchange].append(slippage_bps)
        
        if len(self._historical_slippage[exchange]) > 1000:
            self._historical_slippage[exchange] = self._historical_slippage[exchange][-1000:]
    
    def get_route_history(
        self,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Get recent route selection history."""
        return self._route_history[-limit:]
    
    def get_exchange_stats(self) -> Dict[str, Dict[str, Any]]:
        """Get statistics for all tracked exchanges."""
        stats = {}
        
        for exchange, latency in self._latency_tracker.items():
            stats[exchange] = {
                "avg_latency_ms": latency.avg_latency_ms,
                "p50_latency_ms": latency.p50_latency_ms,
                "p99_latency_ms": latency.p99_latency_ms,
            }
        
        for exchange, slippage_list in self._historical_slippage.items():
            if slippage_list:
                if exchange not in stats:
                    stats[exchange] = {}
                stats[exchange].update({
                    "avg_slippage_bps": sum(slippage_list) / len(slippage_list),
                    "max_slippage_bps": max(slippage_list),
                    "slippage_samples": len(slippage_list),
                })
        
        return stats


def create_router(
    weights: Optional[Dict[str, float]] = None,
    **config_kwargs,
) -> SmartRouter:
    """Factory function to create smart router."""
    if weights:
        metric_weights = {RouteMetric(k): v for k, v in weights.items()}
        config = RouterConfig(weights=metric_weights, **config_kwargs)
    else:
        config = RouterConfig(**config_kwargs)
    
    return SmartRouter(config=config)