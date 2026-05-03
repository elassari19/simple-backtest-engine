"""Portfolio Risk Engine - Global portfolio circuit breakers and exposure limits.

This module provides institutional-grade risk management including:
- Global portfolio circuit breakers (max drawdown, daily loss limits)
- Max asset exposure rules
- Order interception middleware for risk checks
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, List, Any


class RiskEventType(Enum):
    """Types of risk events that can be triggered."""
    MAX_DRAWDOWN = "max_drawdown"
    DAILY_LOSS = "daily_loss"
    MAX_EXPOSURE = "max_exposure"
    MAX_POSITION_SIZE = "max_position_size"
    MAX_LEVERAGE = "max_leverage"
    CIRCUIT_BREAKER = "circuit_breaker"


class RiskAction(Enum):
    """Actions to take when a risk limit is breached."""
    REJECT = "reject"  # Reject the order
    WARN = "warn"      # Allow but warn
    CLOSE_ALL = "close_all"  # Close all positions
    PAUSE_TRADING = "pause_trading"  # Pause all trading


@dataclass
class RiskLimit:
    """Configuration for a risk limit."""
    name: str
    limit_value: float
    action: RiskAction = RiskAction.REJECT
    enabled: bool = True


@dataclass
class RiskCheckResult:
    """Result of a risk check."""
    passed: bool
    event_type: RiskEventType
    message: str
    action_taken: RiskAction = RiskAction.REJECT
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExposureLimit:
    """Max exposure limit for a single asset."""
    symbol: str
    max_position_pct: float = 0.20  # 20% of portfolio by default
    max_position_value: float = 0.0  # 0 = use percentage


class PortfolioRiskManager:
    """Manages global portfolio risk limits.
    
    Provides:
    - Circuit breakers (max drawdown, daily loss)
    - Exposure limits per asset
    - Order interception for risk validation
    """
    
    def __init__(
        self,
        initial_balance: float = 100000.0,
        max_drawdown_pct: float = 0.20,  # 20% max drawdown
        max_daily_loss_pct: float = 0.05,  # 5% max daily loss
    ):
        self.initial_balance = initial_balance
        self.max_drawdown_pct = max_drawdown_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        
        self._peak_equity = initial_balance
        self._daily_start_balance = initial_balance
        self._daily_start_time = datetime.utcnow()
        
        self._exposure_limits: Dict[str, ExposureLimit] = {}
        self._risk_limits: Dict[str, RiskLimit] = {}
        
        self._trading_paused = False
        self._circuit_breaker_triggered = False
        
        self._init_default_limits()
    
    def _init_default_limits(self) -> None:
        """Initialize default risk limits."""
        self._risk_limits["max_drawdown"] = RiskLimit(
            name="max_drawdown",
            limit_value=self.max_drawdown_pct,
            action=RiskAction.PAUSE_TRADING,
        )
        
        self._risk_limits["max_daily_loss"] = RiskLimit(
            name="max_daily_loss",
            limit_value=self.max_daily_loss_pct,
            action=RiskAction.WARN,
        )
    
    @property
    def is_trading_paused(self) -> bool:
        return self._trading_paused
    
    @property
    def circuit_breaker_triggered(self) -> bool:
        return self._circuit_breaker_triggered
    
    def set_exposure_limit(self, symbol: str, max_pct: float = 0.20, max_value: float = 0.0) -> None:
        """Set max exposure limit for an asset."""
        self._exposure_limits[symbol] = ExposureLimit(
            symbol=symbol,
            max_position_pct=max_pct,
            max_position_value=max_value,
        )
    
    def get_exposure_limit(self, symbol: str) -> Optional[ExposureLimit]:
        """Get exposure limit for an asset."""
        return self._exposure_limits.get(symbol)
    
    def remove_exposure_limit(self, symbol: str) -> None:
        """Remove exposure limit for an asset."""
        if symbol in self._exposure_limits:
            del self._exposure_limits[symbol]
    
    def update_balance(self, current_equity: float) -> None:
        """Update current equity for drawdown tracking."""
        if current_equity > self._peak_equity:
            self._peak_equity = current_equity
    
    def reset_daily_losses(self) -> None:
        """Reset daily loss tracking (called at start of new trading day)."""
        self._daily_start_balance = self._peak_equity
        self._daily_start_time = datetime.utcnow()
    
    def check_order_risk(
        self,
        symbol: str,
        side: str,
        amount: float,
        price: float,
        current_equity: float,
        current_positions: Dict[str, float],  # symbol -> position value
    ) -> RiskCheckResult:
        """Check if an order passes risk validation.
        
        This is the main entry point for order interception.
        Checks:
        1. Trading is not paused
        2. Circuit breaker not triggered
        3. Max drawdown not exceeded
        4. Daily loss limit not exceeded
        5. Asset exposure limits not exceeded
        """
        if self._trading_paused:
            return RiskCheckResult(
                passed=False,
                event_type=RiskEventType.CIRCUIT_BREAKER,
                message="Trading is paused due to risk limit breach",
                action_taken=RiskAction.REJECT,
            )
        
        if self._circuit_breaker_triggered:
            return RiskCheckResult(
                passed=False,
                event_type=RiskEventType.CIRCUIT_BREAKER,
                message="Circuit breaker triggered - trading disabled",
                action_taken=RiskAction.PAUSE_TRADING,
            )
        
        result = self._check_max_drawdown(current_equity)
        if not result.passed:
            return result
        
        result = self._check_daily_loss(current_equity)
        if not result.passed:
            return result
        
        result = self._check_exposure_limit(
            symbol, side, amount, price, current_equity, current_positions
        )
        if not result.passed:
            return result
        
        return RiskCheckResult(
            passed=True,
            event_type=RiskEventType.MAX_EXPOSURE,
            message="Order passed risk checks",
        )
    
    def _check_max_drawdown(self, current_equity: float) -> RiskCheckResult:
        """Check if max drawdown limit is breached."""
        limit = self._risk_limits.get("max_drawdown")
        
        if not limit or not limit.enabled:
            return RiskCheckResult(
                passed=True,
                event_type=RiskEventType.MAX_DRAWDOWN,
                message="Max drawdown check skipped",
            )
        
        if current_equity > self._peak_equity:
            self._peak_equity = current_equity
        
        drawdown = self._peak_equity - current_equity
        drawdown_pct = drawdown / self._peak_equity if self._peak_equity > 0 else 0
        
        if drawdown_pct >= limit.limit_value:
            self._trading_paused = True
            self._circuit_breaker_triggered = True
            
            return RiskCheckResult(
                passed=False,
                event_type=RiskEventType.MAX_DRAWDOWN,
                message=f"Max drawdown exceeded: {drawdown_pct*100:.2f}% (limit: {limit.limit_value*100}%)",
                action_taken=limit.action,
                details={
                    "drawdown_pct": drawdown_pct,
                    "limit_pct": limit.limit_value,
                    "peak_equity": self._peak_equity,
                    "current_equity": current_equity,
                },
            )
        
        return RiskCheckResult(
            passed=True,
            event_type=RiskEventType.MAX_DRAWDOWN,
            message=f"Drawdown: {drawdown_pct*100:.2f}%",
        )
    
    def _check_daily_loss(self, current_equity: float) -> RiskCheckResult:
        """Check if daily loss limit is breached."""
        limit = self._risk_limits.get("max_daily_loss")
        
        if not limit or not limit.enabled:
            return RiskCheckResult(
                passed=True,
                event_type=RiskEventType.DAILY_LOSS,
                message="Daily loss check skipped",
            )
        
        daily_loss = self._daily_start_balance - current_equity
        daily_loss_pct = daily_loss / self._daily_start_balance if self._daily_start_balance > 0 else 0
        
        if daily_loss_pct >= limit.limit_value:
            return RiskCheckResult(
                passed=False,
                event_type=RiskEventType.DAILY_LOSS,
                message=f"Daily loss limit exceeded: {daily_loss_pct*100:.2f}% (limit: {limit.limit_value*100}%)",
                action_taken=limit.action,
                details={
                    "daily_loss_pct": daily_loss_pct,
                    "limit_pct": limit.limit_value,
                    "daily_start_balance": self._daily_start_balance,
                    "current_equity": current_equity,
                },
            )
        
        return RiskCheckResult(
            passed=True,
            event_type=RiskEventType.DAILY_LOSS,
            message=f"Daily loss: {daily_loss_pct*100:.2f}%",
        )
    
    def _check_exposure_limit(
        self,
        symbol: str,
        side: str,
        amount: float,
        price: float,
        current_equity: float,
        current_positions: Dict[str, float],
    ) -> RiskCheckResult:
        """Check if adding this order would exceed asset exposure limits."""
        new_position_value = amount * price
        
        existing_value = current_positions.get(symbol, 0.0)
        
        if side.upper() == "SELL":
            new_exposure = max(0, existing_value - new_position_value)
        else:
            new_exposure = existing_value + new_position_value
        
        limit = self._exposure_limits.get(symbol)
        
        if limit is None:
            default_limit = ExposureLimit(
                symbol=symbol,
                max_position_pct=0.20,
                max_position_value=0.0,
            )
            limit = default_limit
        
        exposure_pct = new_exposure / current_equity if current_equity > 0 else 0
        
        max_allowed = (
            limit.max_position_value
            if limit.max_position_value > 0
            else current_equity * limit.max_position_pct
        )
        
        if new_exposure > max_allowed:
            return RiskCheckResult(
                passed=False,
                event_type=RiskEventType.MAX_EXPOSURE,
                message=f"Exposure limit exceeded for {symbol}: {exposure_pct*100:.2f}% (max: {limit.max_position_pct*100}%)",
                action_taken=RiskAction.REJECT,
                details={
                    "symbol": symbol,
                    "exposure_pct": exposure_pct,
                    "limit_pct": limit.max_position_pct,
                    "new_exposure": new_exposure,
                    "max_allowed": max_allowed,
                },
            )
        
        return RiskCheckResult(
            passed=True,
            event_type=RiskEventType.MAX_EXPOSURE,
            message=f"Exposure for {symbol}: {exposure_pct*100:.2f}%",
        )
    
    def get_current_exposure(
        self,
        symbol: str,
        current_positions: Dict[str, float],
        current_equity: float,
    ) -> float:
        """Get current exposure percentage for a symbol."""
        position_value = current_positions.get(symbol, 0.0)
        return position_value / current_equity if current_equity > 0 else 0
    
    def get_all_exposures(
        self,
        current_positions: Dict[str, float],
        current_equity: float,
    ) -> Dict[str, float]:
        """Get exposure percentages for all positions."""
        return {
            symbol: value / current_equity if current_equity > 0 else 0
            for symbol, value in current_positions.items()
        }
    
    def get_risk_status(self) -> Dict[str, Any]:
        """Get current risk status."""
        return {
            "trading_paused": self._trading_paused,
            "circuit_breaker_triggered": self._circuit_breaker_triggered,
            "peak_equity": self._peak_equity,
            "initial_balance": self.initial_balance,
            "max_drawdown_pct": self.max_drawdown_pct,
            "max_daily_loss_pct": self.max_daily_loss_pct,
            "exposure_limits": {
                symbol: {
                    "max_pct": limit.max_position_pct,
                    "max_value": limit.max_position_value,
                }
                for symbol, limit in self._exposure_limits.items()
            },
        }
    
    def resume_trading(self) -> bool:
        """Manually resume trading after a circuit breaker."""
        was_paused = self._trading_paused
        self._trading_paused = False
        return was_paused
    
    def reset_circuit_breaker(self) -> None:
        """Reset circuit breaker state."""
        self._circuit_breaker_triggered = False
        self._trading_paused = False
        self._peak_equity = self.initial_balance
        self._daily_start_balance = self.initial_balance