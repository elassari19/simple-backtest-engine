"""Base Strategy Interface - Abstract strategy base class."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Dict, Any, List
from uuid import uuid4

from core.types import Candle, Order, OrderSide, OrderType, Position


class BaseStrategy(ABC):
    """Abstract base class for trading strategies.

    A strategy defines entry/exit logic and must work identically
    across Replay, Paper, and Live trading modes.
    """

    def __init__(self, name: str = "BaseStrategy"):
        self.id = str(uuid4())
        self.name = name
        self.symbols: List[str] = []
        self.parameters: Dict[str, Any] = {}
        self._indicators: Dict[str, Any] = {}
        self._last_candle: Optional[Candle] = None

    @abstractmethod
    async def on_init(self) -> None:
        """Initialize strategy - register indicators, subscribe to symbols."""
        pass

    @abstractmethod
    async def on_candle(self, candle: Candle) -> None:
        """Main evaluation loop called every new OHLCV bar.
        
        This is where the strategy evaluates entry/exit conditions.
        """
        pass

    async def on_tick(self, tick: Dict[str, Any]) -> None:
        """Optional high-frequency loop for sub-candle execution.
        
        Called on every price tick when in live mode with tick data.
        """
        pass

    async def on_order_update(self, order: Order) -> None:
        """Callback when an order is filled, partially filled, or cancelled.
        
        Use this to track order execution and adjust position management.
        """
        pass

    def register_indicator(self, name: str, value: Any) -> None:
        """Register an indicator for tracking and calculation."""
        self._indicators[name] = value

    def get_indicator(self, name: str) -> Optional[Any]:
        """Get the value of a registered indicator."""
        return self._indicators.get(name)

    def update_indicator(self, name: str, value: Any) -> None:
        """Update an indicator's value."""
        if name in self._indicators:
            self._indicators[name] = value

    @property
    def last_candle(self) -> Optional[Candle]:
        return self._last_candle

    def set_parameters(self, params: Dict[str, Any]) -> None:
        """Set strategy parameters."""
        self.parameters.update(params)

    def get_parameter(self, key: str, default: Any = None) -> Any:
        """Get a strategy parameter."""
        return self.parameters.get(key, default)