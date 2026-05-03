"""Walk-Forward validation pipeline for strategy parameter optimization."""

from dataclasses import dataclass, field
from typing import Any, Callable, Optional
import numpy as np


@dataclass
class WalkForwardWindow:
    """Single walk-forward window with train/test split."""

    train_start: float
    train_end: float
    test_start: float
    test_end: float
    optimized_params: Optional[dict[str, float]] = None
    test_metrics: Optional[dict[str, float]] = None


@dataclass
class WalkForwardConfig:
    """Configuration for Walk-Forward validation."""

    train_size: float = 0.7
    test_size: float = 0.3
    step_size: float = 0.2
    min_train_periods: int = 100
    param_ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    optimize_on_train: bool = True


@dataclass
class WalkForwardResult:
    """Results from walk-forward validation."""

    windows: list[WalkForwardWindow]
    avg_test_sharpe: float
    avg_test_return: float
    avg_test_drawdown: float
    stability_score: float
    train_metrics: list[dict[str, float]] = field(default_factory=list)
    test_metrics: list[dict[str, float]] = field(default_factory=list)


class WalkForwardValidator:
    """Walk-Forward validation pipeline for rolling window optimization."""

    def __init__(
        self,
        config: WalkForwardConfig,
        optimize_func: Callable[[dict[str, float], list[Any]], dict[str, float]],
        backtest_func: Callable[[dict[str, float], list[Any]], dict[str, float]],
    ):
        self.config = config
        self.optimize_func = optimize_func
        self.backtest_func = backtest_func

    def _create_windows(self, data_length: int) -> list[WalkForwardWindow]:
        """Create rolling train/test windows."""
        windows = []
        position = 0.0

        while position + self.config.train_size + self.config.test_size <= 1.0:
            train_end = position + self.config.train_size
            test_end = train_end + self.config.test_size

            window = WalkForwardWindow(
                train_start=position,
                train_end=train_end,
                test_start=train_end,
                test_end=test_end,
            )
            windows.append(window)

            position += self.config.step_size

        return windows

    def run(
        self, data: list[Any], metric_func: Callable[[dict], float] = lambda x: x.get("sharpe", 0)
    ) -> WalkForwardResult:
        """Execute walk-forward validation across all windows."""
        data_length = len(data)
        
        if data_length < self.config.min_train_periods:
            raise ValueError(f"Data length {data_length} too small for validation")

        windows = self._create_windows(data_length)
        
        train_metrics = []
        test_metrics = []
        sharpe_values = []
        return_values = []
        drawdown_values = []

        for i, window in enumerate(windows):
            train_start_idx = int(window.train_start * data_length)
            train_end_idx = int(window.train_end * data_length)
            test_start_idx = int(window.test_start * data_length)
            test_end_idx = int(window.test_end * data_length)

            train_data = data[train_start_idx:train_end_idx]
            test_data = data[test_start_idx:test_end_idx]

            if self.config.optimize_on_train:
                optimized_params = self.optimize_func(self.config.param_ranges, train_data)
                window.optimized_params = optimized_params
            else:
                optimized_params = self.config.param_ranges
                window.optimized_params = {}

            train_result = self.backtest_func(optimized_params, train_data)
            test_result = self.backtest_func(optimized_params, test_data)

            window.test_metrics = test_result
            train_metrics.append(train_result)
            test_metrics.append(test_result)

            sharpe_values.append(test_result.get("sharpe", 0))
            return_values.append(test_result.get("total_return", 0))
            drawdown_values.append(test_result.get("max_drawdown", 0))

        avg_test_sharpe = np.mean(sharpe_values)
        avg_test_return = np.mean(return_values)
        avg_test_drawdown = np.mean(drawdown_values)
        stability_score = np.std(sharpe_values) / (abs(avg_test_sharpe) + 1e-6)

        return WalkForwardResult(
            windows=windows,
            avg_test_sharpe=avg_test_sharpe,
            avg_test_return=avg_test_return,
            avg_test_drawdown=avg_test_drawdown,
            stability_score=stability_score,
            train_metrics=train_metrics,
            test_metrics=test_metrics,
        )