"""Risk API endpoints for portfolio risk management and correlation analysis."""

import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core.risk.portfolio_risk import (
    PortfolioRiskManager,
    RiskCheckResult,
    RiskEventType,
    RiskAction,
)
from core.risk.correlation import (
    CorrelationEngine,
    CorrelationMatrix,
    RebalanceRecommendation,
)

router = APIRouter(prefix="/risk", tags=["risk"])

_risk_managers: Dict[str, PortfolioRiskManager] = {}
_correlation_engines: Dict[str, CorrelationEngine] = {}


class RiskStatusResponse(BaseModel):
    trading_paused: bool
    circuit_breaker_triggered: bool
    peak_equity: float
    initial_balance: float
    max_drawdown_pct: float
    max_daily_loss_pct: float
    exposure_limits: Dict[str, Dict[str, float]]


class RiskCheckRequest(BaseModel):
    symbol: str
    side: str  # BUY or SELL
    amount: float
    price: float
    current_equity: float
    current_positions: Dict[str, float]  # symbol -> position value


class RiskCheckResponse(BaseModel):
    passed: bool
    event_type: str
    message: str
    action_taken: str
    details: Dict[str, Any]


class ExposureLimitRequest(BaseModel):
    symbol: str
    max_pct: float = 0.20
    max_value: float = 0.0


class AddReturnsRequest(BaseModel):
    strategy_id: str
    strategy_name: str
    timestamps: List[str]
    equity_values: List[float]


class CorrelationMatrixResponse(BaseModel):
    strategies: List[str]
    matrix: List[List[float]]
    timestamp: str
    lookback_days: int


class HighCorrelationPair(BaseModel):
    strategy_a: str
    strategy_b: str
    correlation: float


class RebalanceResponse(BaseModel):
    recommendations: Dict[str, float]
    rationale: str
    high_correlation_pairs: List[HighCorrelationPair]


@router.post("/init/{workspace_id}")
async def init_risk_manager(
    workspace_id: str,
    initial_balance: float = 100000.0,
    max_drawdown_pct: float = 0.20,
    max_daily_loss_pct: float = 0.05,
) -> Dict[str, Any]:
    """Initialize a risk manager for a workspace."""
    manager = PortfolioRiskManager(
        initial_balance=initial_balance,
        max_drawdown_pct=max_drawdown_pct,
        max_daily_loss_pct=max_daily_loss_pct,
    )
    _risk_managers[workspace_id] = manager
    
    return {
        "workspace_id": workspace_id,
        "status": "initialized",
        "initial_balance": initial_balance,
    }


@router.get("/status/{workspace_id}")
async def get_risk_status(workspace_id: str) -> RiskStatusResponse:
    """Get current risk status for a workspace."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    status = manager.get_risk_status()
    
    return RiskStatusResponse(**status)


@router.post("/check/{workspace_id}")
async def check_order_risk(
    workspace_id: str,
    request: RiskCheckRequest,
) -> RiskCheckResponse:
    """Check if an order passes risk validation."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    
    result = manager.check_order_risk(
        symbol=request.symbol,
        side=request.side,
        amount=request.amount,
        price=request.price,
        current_equity=request.current_equity,
        current_positions=request.current_positions,
    )
    
    return RiskCheckResponse(
        passed=result.passed,
        event_type=result.event_type.value,
        message=result.message,
        action_taken=result.action_taken.value,
        details=result.details,
    )


@router.post("/exposure-limit/{workspace_id}")
async def set_exposure_limit(
    workspace_id: str,
    request: ExposureLimitRequest,
) -> Dict[str, Any]:
    """Set max exposure limit for an asset."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    manager.set_exposure_limit(
        symbol=request.symbol,
        max_pct=request.max_pct,
        max_value=request.max_value,
    )
    
    return {
        "workspace_id": workspace_id,
        "symbol": request.symbol,
        "max_pct": request.max_pct,
        "max_value": request.max_value,
    }


@router.delete("/exposure-limit/{workspace_id}/{symbol}")
async def remove_exposure_limit(
    workspace_id: str,
    symbol: str,
) -> Dict[str, Any]:
    """Remove exposure limit for an asset."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    manager.remove_exposure_limit(symbol)
    
    return {
        "workspace_id": workspace_id,
        "symbol": symbol,
        "status": "removed",
    }


@router.post("/update-balance/{workspace_id}")
async def update_balance(
    workspace_id: str,
    current_equity: float,
) -> Dict[str, Any]:
    """Update current equity for drawdown tracking."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    manager.update_balance(current_equity)
    
    return {
        "workspace_id": workspace_id,
        "current_equity": current_equity,
    }


@router.post("/resume/{workspace_id}")
async def resume_trading(workspace_id: str) -> Dict[str, Any]:
    """Manually resume trading after a circuit breaker."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    was_paused = manager.resume_trading()
    
    return {
        "workspace_id": workspace_id,
        "trading_resumed": was_paused,
    }


@router.post("/reset-circuit-breaker/{workspace_id}")
async def reset_circuit_breaker(workspace_id: str) -> Dict[str, Any]:
    """Reset circuit breaker state."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    manager.reset_circuit_breaker()
    
    return {
        "workspace_id": workspace_id,
        "circuit_breaker_reset": True,
    }


@router.post("/exposures/{workspace_id}")
async def get_all_exposures(
    workspace_id: str,
    current_positions: Dict[str, float],
    current_equity: float,
) -> Dict[str, float]:
    """Get exposure percentages for all positions."""
    if workspace_id not in _risk_managers:
        raise HTTPException(status_code=404, detail="Risk manager not initialized")
    
    manager = _risk_managers[workspace_id]
    exposures = manager.get_all_exposures(current_positions, current_equity)
    
    return exposures


@router.post("/correlation/init/{workspace_id}")
async def init_correlation_engine(
    workspace_id: str,
    high_correlation_threshold: float = 0.7,
    minimum_observations: int = 30,
) -> Dict[str, Any]:
    """Initialize correlation engine for a workspace."""
    engine = CorrelationEngine(
        high_correlation_threshold=high_correlation_threshold,
        minimum_observations=minimum_observations,
    )
    _correlation_engines[workspace_id] = engine
    
    return {
        "workspace_id": workspace_id,
        "status": "initialized",
    }


@router.post("/correlation/returns/{workspace_id}")
async def add_strategy_returns(
    workspace_id: str,
    request: AddReturnsRequest,
) -> Dict[str, Any]:
    """Add returns for a strategy."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    
    timestamps = [datetime.fromisoformat(t) for t in request.timestamps]
    
    engine.add_strategy_returns(
        strategy_id=request.strategy_id,
        strategy_name=request.strategy_name,
        timestamps=timestamps,
        equity_values=request.equity_values,
    )
    
    return {
        "workspace_id": workspace_id,
        "strategy_id": request.strategy_id,
        "status": "added",
    }


@router.get("/correlation/matrix/{workspace_id}")
async def get_correlation_matrix(
    workspace_id: str,
    lookback_days: Optional[int] = None,
) -> CorrelationMatrixResponse:
    """Get correlation matrix for all strategies."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    matrix = engine.compute_correlation_matrix(lookback_days)
    
    if matrix is None:
        raise HTTPException(
            status_code=400,
            detail="Insufficient data for correlation calculation",
        )
    
    return CorrelationMatrixResponse(
        strategies=matrix.strategies,
        matrix=matrix.matrix,
        timestamp=matrix.timestamp.isoformat(),
        lookback_days=matrix.lookback_days,
    )


@router.get("/correlation/high-pairs/{workspace_id}")
async def get_high_correlation_pairs(
    workspace_id: str,
    threshold: Optional[float] = None,
    lookback_days: Optional[int] = None,
) -> List[HighCorrelationPair]:
    """Get strategy pairs with correlation above threshold."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    pairs = engine.get_high_correlation_pairs(threshold, lookback_days)
    
    return [
        HighCorrelationPair(strategy_a=a, strategy_b=b, correlation=c)
        for a, b, c in pairs
    ]


@router.get("/correlation/between/{workspace_id}/{strategy_a}/{strategy_b}")
async def get_correlation_between(
    workspace_id: str,
    strategy_a: str,
    strategy_b: str,
    lookback_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Get correlation between two strategies."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    corr = engine.get_correlation_between(strategy_a, strategy_b, lookback_days)
    
    if corr is None:
        raise HTTPException(
            status_code=404,
            detail="One or both strategies not found",
        )
    
    return {
        "strategy_a": strategy_a,
        "strategy_b": strategy_b,
        "correlation": corr,
    }


@router.post("/correlation/rebalance/{workspace_id}")
async def get_rebalance_recommendation(
    workspace_id: str,
    current_weights: Dict[str, float],
    lookback_days: Optional[int] = None,
) -> RebalanceResponse:
    """Get capital rebalancing recommendation."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    rec = engine.recommend_rebalancing(current_weights, lookback_days)
    
    if rec is None:
        raise HTTPException(
            status_code=400,
            detail="Insufficient data for rebalancing calculation",
        )
    
    return RebalanceResponse(
        recommendations=rec.recommendations,
        rationale=rec.rationale,
        high_correlation_pairs=[
            HighCorrelationPair(strategy_a=a, strategy_b=b, correlation=c)
            for a, b, c in rec.high_correlation_pairs
        ],
    )


@router.get("/correlation/summary/{workspace_id}")
async def get_correlation_summary(workspace_id: str) -> Dict[str, Any]:
    """Get summary of correlation analysis."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    summary = engine.get_correlation_summary()
    
    return summary


@router.get("/correlation/volatility/{workspace_id}/{strategy_id}")
async def get_strategy_volatility(
    workspace_id: str,
    strategy_id: str,
    lookback_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Get annualized volatility for a strategy."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    vol = engine.get_volatility(strategy_id, lookback_days)
    
    if vol is None:
        raise HTTPException(
            status_code=404,
            detail="Strategy not found or insufficient data",
        )
    
    return {
        "strategy_id": strategy_id,
        "volatility": vol,
    }


@router.get("/correlation/returns/{workspace_id}/{strategy_id}")
async def get_cumulative_returns(
    workspace_id: str,
    strategy_id: str,
    lookback_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Get cumulative return for a strategy."""
    if workspace_id not in _correlation_engines:
        raise HTTPException(status_code=404, detail="Correlation engine not initialized")
    
    engine = _correlation_engines[workspace_id]
    ret = engine.get_cumulative_returns(strategy_id, lookback_days)
    
    if ret is None:
        raise HTTPException(
            status_code=404,
            detail="Strategy not found or insufficient data",
        )
    
    return {
        "strategy_id": strategy_id,
        "cumulative_return": ret,
    }