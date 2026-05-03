"""Performance Tracker - Equity curve and PnL tracking."""

from datetime import datetime
from typing import List, Optional
from dataclasses import dataclass, field

from core.types import Position, Order, OrderSide


@dataclass
class Trade:
    """Represent a completed trade."""
    id: str
    symbol: str
    side: OrderSide
    entry_price: float
    exit_price: float
    amount: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    commission: float = 0.0
    reason: str = "exit"


@dataclass
class EquityPoint:
    """Single equity curve data point."""
    timestamp: datetime
    equity: float
    balance: float
    unrealized_pnl: float
    realized_pnl: float
    positions_count: int


@dataclass
class PerformanceMetrics:
    """Calculated performance metrics."""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0


class PerformanceTracker:
    """Track performance metrics and equity curve during backtest/live trading.
    
    Maintains:
    - Equity curve (time series of account equity)
    - Completed trades list
    - Real-time metrics calculation
    """
    
    def __init__(self, initial_balance: float = 10000.0):
        self.initial_balance = initial_balance
        self._current_balance = initial_balance
        self._equity_curve: List[EquityPoint] = []
        self._trades: List[Trade] = []
        self._closed_positions: dict[str, Position] = {}
        self._peak_equity = initial_balance
        self._max_drawdown = 0.0
    
    @property
    def equity_curve(self) -> List[EquityPoint]:
        return self._equity_curve
    
    @property
    def trades(self) -> List[Trade]:
        return self._trades
    
    @property
    def current_equity(self) -> float:
        return self._current_balance + self._unrealized_pnl
    
    @property
    def unrealized_pnl(self) -> float:
        return self._unrealized_pnl
    
    @property
    def realized_pnl(self) -> float:
        return sum(t.pnl for t in self._trades)
    
    @property
    def metrics(self) -> PerformanceMetrics:
        return self._calculate_metrics()
    
    def record_equity(
        self,
        timestamp: datetime,
        balance: float,
        unrealized_pnl: float,
        positions_count: int = 0,
    ) -> None:
        """Record an equity point."""
        self._current_balance = balance
        
        equity = balance + unrealized_pnl
        realized = self.realized_pnl
        
        point = EquityPoint(
            timestamp=timestamp,
            equity=equity,
            balance=balance,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized,
            positions_count=positions_count,
        )
        self._equity_curve.append(point)
        
        if equity > self._peak_equity:
            self._peak_equity = equity
        
        drawdown = self._peak_equity - equity
        if drawdown > self._max_drawdown:
            self._max_drawdown = drawdown
    
    def update_unrealized_pnl(self, positions: List[Position], prices: dict[str, float]) -> None:
        """Update unrealized PnL from current prices."""
        total_unrealized = 0.0
        
        for position in positions:
            if position.closed_at is None:
                current_price = prices.get(position.symbol)
                if current_price is not None:
                    if position.side == OrderSide.BUY:
                        pnl = (current_price - position.entry_price) * position.amount
                    else:
                        pnl = (position.entry_price - current_price) * position.amount
                else:
                    pnl = 0.0
                position.unrealized_pnl = pnl
                total_unrealized += pnl
        
        self._unrealized_pnl = total_unrealized
    
    def record_trade(self, position: Position, exit_price: float, reason: str = "exit") -> None:
        """Record a completed trade."""
        if position.closed_at is None:
            return
        
        if position.side == OrderSide.BUY:
            pnl = (exit_price - position.entry_price) * position.amount
        else:
            pnl = (position.entry_price - exit_price) * position.amount
        
        trade = Trade(
            id=position.id,
            symbol=position.symbol,
            side=position.side,
            entry_price=position.entry_price,
            exit_price=exit_price,
            amount=position.amount,
            entry_time=position.opened_at,
            exit_time=position.closed_at,
            pnl=pnl - position.commission - position.realized_pnl + pnl,
            commission=position.commission,
            reason=reason,
        )
        self._trades.append(trade)
    
    def _calculate_metrics(self) -> PerformanceMetrics:
        """Calculate performance metrics from closed trades."""
        if not self._trades:
            return PerformanceMetrics()
        
        total_trades = len(self._trades)
        winning_trades = [t for t in self._trades if t.pnl > 0]
        losing_trades = [t for t in self._trades if t.pnl <= 0]
        
        win_rate = len(winning_trades) / total_trades if total_trades > 0 else 0.0
        
        total_pnl = sum(t.pnl for t in self._trades)
        gross_profit = sum(t.pnl for t in winning_trades)
        gross_loss = abs(sum(t.pnl for t in losing_trades))
        
        avg_win = gross_profit / len(winning_trades) if winning_trades else 0.0
        avg_loss = gross_loss / len(losing_trades) if losing_trades else 0.0
        
        profit_factor = (
            gross_profit / gross_loss if gross_loss > 0 else float("inf")
        )
        
        max_dd_pct = (
            (self._max_drawdown / self._peak_equity * 100)
            if self._peak_equity > 0 else 0.0
        )
        
        return PerformanceMetrics(
            total_trades=total_trades,
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            gross_profit=gross_profit,
            gross_loss=gross_loss,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            max_drawdown=self._max_drawdown,
            max_drawdown_pct=max_dd_pct,
        )
    
    def get_summary(self) -> dict:
        """Get performance summary as dictionary."""
        m = self.metrics
        return {
            "initial_balance": self.initial_balance,
            "current_equity": self.current_equity,
            "total_return_pct": (
                (self.current_equity / self.initial_balance - 1) * 100
                if self.initial_balance > 0 else 0.0
            ),
            "total_trades": m.total_trades,
            "winning_trades": m.winning_trades,
            "losing_trades": m.losing_trades,
            "win_rate": m.win_rate * 100,
            "total_pnl": m.total_pnl,
            "gross_profit": m.gross_profit,
            "gross_loss": m.gross_loss,
            "profit_factor": m.profit_factor,
            "max_drawdown": m.max_drawdown,
            "max_drawdown_pct": m.max_drawdown_pct,
        }