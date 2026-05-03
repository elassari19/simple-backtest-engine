"""API endpoints for Smart Exchange Routing."""

from typing import Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db, get_current_user
from ...core.routing import (
    OrderBookCache,
    get_orderbook_cache,
    SmartRouter,
    create_router,
    RouterConfig,
    SplitAlgorithm,
    OrderSplitter,
)


router = APIRouter(prefix="/api/v1/routing", tags=["Smart Routing"])


class OrderBookUpdateRequest(BaseModel):
    """Request to update order book data."""
    exchange: str
    symbol: str
    bids: List[List[float]]
    asks: List[List[float]]


class RouteScoreRequest(BaseModel):
    """Request for route scoring."""
    symbol: str = Field(..., description="Trading pair")
    side: str = Field(..., pattern="^(buy|sell)$")
    amount: float = Field(..., gt=0)
    routes: Optional[List[str]] = None


class RouteScoreResponse(BaseModel):
    """Response with route scores."""
    routes: List[Dict]
    selected_routes: List[Dict]
    allocations: Dict[str, float]


class SplitOrderRequest(BaseModel):
    """Request to create a split order."""
    symbol: str
    side: str
    amount: float
    algorithm: str = Field(default="twap", pattern="^(twap|vwap|pov|adaptive)$")
    num_slices: int = Field(default=10, ge=2, le=100)
    slice_duration_seconds: int = Field(default=60, ge=10, le=3600)


class SplitOrderResponse(BaseModel):
    """Response for split order creation."""
    plan_id: str
    status: str
    slices: List[Dict]


class OrderSplitControlRequest(BaseModel):
    """Request to control order split execution."""
    plan_id: str
    action: str = Field(..., pattern="^(pause|resume|cancel)$")


class RouterConfigRequest(BaseModel):
    """Request to update router configuration."""
    weights: Optional[Dict[str, float]] = None
    min_liquidity_factor: Optional[float] = None
    max_slippage_bps: Optional[float] = None
    max_latency_ms: Optional[float] = None
    min_score_threshold: Optional[float] = None


_orderbook_cache: Optional[OrderBookCache] = None
_smart_routers: Dict[str, SmartRouter] = {}
_order_splitters: Dict[str, OrderSplitter] = {}


def get_orderbook_cache() -> OrderBookCache:
    """Get or create order book cache."""
    global _orderbook_cache
    if _orderbook_cache is None:
        _orderbook_cache = OrderBookCache()
    return _orderbook_cache


def get_smart_router(workspace_id: str = "default") -> SmartRouter:
    """Get or create smart router for workspace."""
    global _smart_routers
    
    if workspace_id not in _smart_routers:
        cache = get_orderbook_cache()
        _smart_routers[workspace_id] = SmartRouter(orderbook_cache=cache)
    
    return _smart_routers[workspace_id]


def get_order_splitter(workspace_id: str = "default") -> OrderSplitter:
    """Get or create order splitter for workspace."""
    global _order_splitters
    
    if workspace_id not in _order_splitters:
        _order_splitters[workspace_id] = OrderSplitter()
    
    return _order_splitters[workspace_id]


@router.post("/orderbook/update")
async def update_orderbook(
    request: OrderBookUpdateRequest,
    workspace_id: str = "default",
):
    """Update order book data for an exchange/symbol."""
    cache = get_orderbook_cache()
    
    await cache.update(
        exchange=request.exchange,
        symbol=request.symbol,
        bids=request.bids,
        asks=request.asks,
    )
    
    return {"status": "updated", "exchange": request.exchange, "symbol": request.symbol}


@router.get("/orderbook/{symbol}")
async def get_orderbook(
    symbol: str,
    exchange: Optional[str] = None,
    workspace_id: str = "default",
):
    """Get order book for a symbol."""
    cache = get_orderbook_cache()
    
    if exchange:
        snapshot = await cache.get_snapshot(exchange, symbol)
        if not snapshot:
            raise HTTPException(status_code=404, detail="Order book not found")
        return snapshot.to_dict() if hasattr(snapshot, "to_dict") else {
            "exchange": snapshot.exchange,
            "symbol": snapshot.symbol,
            "bids": [{"price": p.price, "quantity": p.quantity} for p in snapshot.bids],
            "asks": [{"price": p.price, "quantity": p.quantity} for p in snapshot.asks],
            "spread": snapshot.spread,
            "spread_pct": snapshot.spread_pct,
        }
    
    aggregated = await cache.get_aggregated_book(symbol)
    if not aggregated:
        raise HTTPException(status_code=404, detail="No order book data available")
    
    return {
        "symbol": aggregated.symbol,
        "spread": aggregated.spread,
        "mid_price": aggregated.mid_price,
        "aggregated_bids": [{"price": p.price, "quantity": p.quantity} for p in aggregated.aggregated_bids[:10]],
        "aggregated_asks": [{"price": p.price, "quantity": p.quantity} for p in aggregated.aggregated_asks[:10]],
        "sources": list(aggregated.sources.keys()),
    }


@router.get("/orderbook/{symbol}/depth")
async def get_orderbook_depth(
    symbol: str,
    levels: int = 10,
    workspace_id: str = "default",
):
    """Get aggregated depth across all exchanges."""
    cache = get_orderbook_cache()
    depth = await cache.get_total_depth(symbol, levels)
    return depth


@router.post("/score", response_model=RouteScoreResponse)
async def score_routes(
    request: RouteScoreRequest,
    workspace_id: str = "default",
):
    """Score available routes for an order."""
    router = get_smart_router(workspace_id)
    
    routes = await router.score_routes(
        symbol=request.symbol,
        side=request.side,
        amount=request.amount,
    )
    
    selected_routes, allocations = await router.select_best_routes(
        symbol=request.symbol,
        side=request.side,
        amount=request.amount,
    )
    
    return RouteScoreResponse(
        routes=[r.to_dict() for r in routes],
        selected_routes=[r.to_dict() for r in selected_routes],
        allocations=allocations,
    )


@router.post("/split-order", response_model=SplitOrderResponse)
async def create_split_order(
    request: SplitOrderRequest,
    workspace_id: str = "default",
):
    """Create a split order execution plan."""
    splitter = get_order_splitter(workspace_id)
    
    plan_id = str(uuid4())
    
    algorithm_map = {
        "twap": SplitAlgorithm.TWAP,
        "vwap": SplitAlgorithm.VWAP,
        "pov": SplitAlgorithm.POV,
        "adaptive": SplitAlgorithm.ADAPTIVE,
    }
    
    plan = splitter.create_plan(
        plan_id=plan_id,
        symbol=request.symbol,
        side=request.side,
        amount=request.amount,
        algorithm=algorithm_map[request.algorithm],
        num_slices=request.num_slices,
        slice_duration_seconds=request.slice_duration_seconds,
    )
    
    return SplitOrderResponse(
        plan_id=plan.plan_id,
        status=plan.status.value,
        slices=[s.to_dict() for s in plan.slices],
    )


@router.get("/split-order/{plan_id}")
async def get_split_order(
    plan_id: str,
    workspace_id: str = "default",
):
    """Get status of a split order."""
    splitter = get_order_splitter(workspace_id)
    plan = splitter.get_plan(plan_id)
    
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    
    return plan.to_dict()


@router.post("/split-order/control")
async def control_split_order(
    request: OrderSplitControlRequest,
    workspace_id: str = "default",
):
    """Control a split order (pause, resume, cancel)."""
    splitter = get_order_splitter(workspace_id)
    
    if request.action == "pause":
        success = splitter.pause_plan(request.plan_id)
    elif request.action == "resume":
        success = splitter.resume_plan(request.plan_id)
    elif request.action == "cancel":
        success = splitter.cancel_plan(request.plan_id)
    else:
        raise HTTPException(status_code=400, detail="Invalid action")
    
    if not success:
        raise HTTPException(status_code=400, detail="Failed to perform action")
    
    return {"status": "success", "action": request.action}


@router.get("/split-orders")
async def list_split_orders(
    workspace_id: str = "default",
):
    """List all active split orders."""
    splitter = get_order_splitter(workspace_id)
    plans = splitter.get_active_plans()
    
    return {"orders": [p.to_dict() for p in plans]}


@router.get("/router/history")
async def get_router_history(
    limit: int = 50,
    workspace_id: str = "default",
):
    """Get routing decision history."""
    router = get_smart_router(workspace_id)
    history = router.get_route_history(limit)
    
    return {"history": history}


@router.get("/router/stats")
async def get_router_stats(
    workspace_id: str = "default",
):
    """Get exchange statistics."""
    router = get_smart_router(workspace_id)
    stats = router.get_exchange_stats()
    
    return {"exchanges": stats}


@router.get("/router/config")
async def get_router_config(
    workspace_id: str = "default",
):
    """Get router configuration."""
    router = get_smart_router(workspace_id)
    config = router.config
    
    return {
        "weights": {k.value: v for k, v in config.weights.items()},
        "min_liquidity_factor": config.min_liquidity_factor,
        "max_slippage_bps": config.max_slippage_bps,
        "max_latency_ms": config.max_latency_ms,
        "min_score_threshold": config.min_score_threshold,
    }


@router.post("/router/config")
async def update_router_config(
    config: RouterConfigRequest,
    workspace_id: str = "default",
):
    """Update router configuration."""
    router = get_smart_router(workspace_id)
    
    if config.weights:
        from core.routing import RouteMetric
        router.config.weights = {RouteMetric(k): v for k, v in config.weights.items()}
    
    if config.min_liquidity_factor is not None:
        router.config.min_liquidity_factor = config.min_liquidity_factor
    if config.max_slippage_bps is not None:
        router.config.max_slippage_bps = config.max_slippage_bps
    if config.max_latency_ms is not None:
        router.config.max_latency_ms = config.max_latency_ms
    if config.min_score_threshold is not None:
        router.config.min_score_threshold = config.min_score_threshold
    
    return {"status": "updated"}