"""Correlation Engine - Compute Pearson correlation matrix of strategy returns.

This module provides:
- Time series return calculation from equity curves
- Pearson correlation matrix computation
- Rolling correlation analysis
- Capital rebalancing recommendations
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np


@dataclass
class StrategyReturns:
    """Returns time series for a single strategy."""
    strategy_id: str
    strategy_name: str
    timestamps: List[datetime]
    returns: List[float]  # Percentage returns
    equity_values: List[float]
    

@dataclass
class CorrelationPair:
    """Correlation between two strategies."""
    strategy_a: str
    strategy_b: str
    correlation: float
    significance: float  # p-value


@dataclass
class CorrelationMatrix:
    """Full correlation matrix for multiple strategies."""
    strategies: List[str]
    matrix: List[List[float]]
    timestamp: datetime
    lookback_days: int


@dataclass
class RebalanceRecommendation:
    """Capital rebalancing recommendation based on correlation analysis."""
    timestamp: datetime
    recommendations: Dict[str, float]  # strategy_id -> new weight
    rationale: str
    high_correlation_pairs: List[Tuple[str, str, float]]  # Pairs with correlation > threshold


class CorrelationEngine:
    """Compute correlations between strategy returns.
    
    Provides:
    - Return series extraction from equity curves
    - Pearson correlation matrix calculation
    - High-correlation pair detection
    - Rebalancing recommendations
    """
    
    def __init__(
        self,
        high_correlation_threshold: float = 0.7,
        minimum_observations: int = 30,
    ):
        self.high_correlation_threshold = high_correlation_threshold
        self.minimum_observations = minimum_observations
        
        self._strategy_returns: Dict[str, StrategyReturns] = {}
        self._cached_matrix: Optional[CorrelationMatrix] = None
        self._cache_timestamp: Optional[datetime] = None
    
    def add_strategy_returns(
        self,
        strategy_id: str,
        strategy_name: str,
        timestamps: List[datetime],
        equity_values: List[float],
    ) -> None:
        """Add or update returns for a strategy.
        
        Calculates percentage returns from equity curve.
        """
        if len(equity_values) < 2:
            return
        
        returns = []
        for i in range(1, len(equity_values)):
            if equity_values[i-1] > 0:
                ret = (equity_values[i] - equity_values[i-1]) / equity_values[i-1]
                returns.append(ret)
        
        self._strategy_returns[strategy_id] = StrategyReturns(
            strategy_id=strategy_id,
            strategy_name=strategy_name,
            timestamps=timestamps[1:],  # Skip first as we have one less return
            returns=returns,
            equity_values=equity_values[1:],
        )
        
        self._cached_matrix = None
    
    def get_strategy_returns(self, strategy_id: str) -> Optional[StrategyReturns]:
        """Get returns for a strategy."""
        return self._strategy_returns.get(strategy_id)
    
    def compute_correlation_matrix(
        self,
        lookback_days: Optional[int] = None,
        min_periods: Optional[int] = None,
    ) -> Optional[CorrelationMatrix]:
        """Compute Pearson correlation matrix across all strategies."""
        if len(self._strategy_returns) < 2:
            return None
        
        min_periods = min_periods or self.minimum_observations
        
        strategy_ids = list(self._strategy_returns.keys())
        n = len(strategy_ids)
        
        aligned_returns = self._align_returns(strategy_ids, lookback_days)
        
        if aligned_returns is None:
            return None
        
        matrix = []
        for i in range(n):
            row = []
            for j in range(n):
                if i == j:
                    row.append(1.0)
                else:
                    corr = self._pearson_correlation(
                        aligned_returns[i],
                        aligned_returns[j],
                        min_periods,
                    )
                    row.append(corr)
            matrix.append(row)
        
        result = CorrelationMatrix(
            strategies=strategy_ids,
            matrix=matrix,
            timestamp=datetime.utcnow(),
            lookback_days=lookback_days or 30,
        )
        
        self._cached_matrix = result
        self._cache_timestamp = datetime.utcnow()
        
        return result
    
    def _align_returns(
        self,
        strategy_ids: List[str],
        lookback_days: Optional[int] = None,
    ) -> Optional[List[List[float]]]:
        """Align returns across strategies to common time range."""
        if lookback_days:
            cutoff = datetime.utcnow() - timedelta(days=lookback_days)
        
        aligned = []
        
        for sid in strategy_ids:
            returns = self._strategy_returns[sid].returns
            
            if lookback_days:
                ts = self._strategy_returns[sid].timestamps
                start_idx = 0
                for i, t in enumerate(ts):
                    if t >= cutoff:
                        start_idx = i
                        break
                returns = returns[start_idx:]
            
            if len(returns) < self.minimum_observations:
                return None
            
            aligned.append(returns)
        
        min_len = min(len(r) for r in aligned)
        if min_len < self.minimum_observations:
            return None
        
        return [r[:min_len] for r in aligned]
    
    def _pearson_correlation(
        self,
        returns_a: List[float],
        returns_b: List[float],
        min_periods: int,
    ) -> float:
        """Compute Pearson correlation coefficient."""
        if len(returns_a) != len(returns_b):
            return 0.0
        
        if len(returns_a) < min_periods:
            return 0.0
        
        arr_a = np.array(returns_a)
        arr_b = np.array(returns_b)
        
        mean_a = np.mean(arr_a)
        mean_b = np.mean(arr_b)
        
        cov = np.mean((arr_a - mean_a) * (arr_b - mean_b))
        std_a = np.std(arr_a)
        std_b = np.std(arr_b)
        
        if std_a == 0 or std_b == 0:
            return 0.0
        
        return cov / (std_a * std_b)
    
    def get_high_correlation_pairs(
        self,
        threshold: Optional[float] = None,
        lookback_days: Optional[int] = None,
    ) -> List[Tuple[str, str, float]]:
        """Get strategy pairs with correlation above threshold."""
        threshold = threshold or self.high_correlation_threshold
        
        matrix = self.compute_correlation_matrix(lookback_days)
        
        if matrix is None:
            return []
        
        pairs = []
        n = len(matrix.strategies)
        
        for i in range(n):
            for j in range(i + 1, n):
                corr = matrix.matrix[i][j]
                if abs(corr) >= threshold:
                    pairs.append((
                        matrix.strategies[i],
                        matrix.strategies[j],
                        corr,
                    ))
        
        return sorted(pairs, key=lambda x: abs(x[2]), reverse=True)
    
    def get_correlation_between(
        self,
        strategy_a: str,
        strategy_b: str,
        lookback_days: Optional[int] = None,
    ) -> Optional[float]:
        """Get correlation between two specific strategies."""
        matrix = self.compute_correlation_matrix(lookback_days)
        
        if matrix is None:
            return None
        
        try:
            idx_a = matrix.strategies.index(strategy_a)
            idx_b = matrix.strategies.index(strategy_b)
            return matrix.matrix[idx_a][idx_b]
        except (ValueError, IndexError):
            return None
    
    def recommend_rebalancing(
        self,
        current_weights: Dict[str, float],
        lookback_days: Optional[int] = None,
    ) -> Optional[RebalanceRecommendation]:
        """Recommend capital rebalancing based on correlation analysis.
        
        Strategies with high positive correlation should have reduced
        combined weight to minimize correlation risk.
        """
        matrix = self.compute_correlation_matrix(lookback_days)
        
        if matrix is None:
            return None
        
        high_corr_pairs = self.get_high_correlation_pairs(
            self.high_correlation_threshold,
            lookback_days,
        )
        
        if not high_corr_pairs:
            return RebalanceRecommendation(
                timestamp=datetime.utcnow(),
                recommendations=current_weights,
                rationale="No high-correlation pairs detected. Maintain current weights.",
                high_correlation_pairs=[],
            )
        
        new_weights = current_weights.copy()
        
        for strat_a, strat_b, corr in high_corr_pairs:
            if strat_a in new_weights and strat_b in new_weights:
                weight_a = new_weights[strat_a]
                weight_b = new_weights[strat_b]
                
                combined = weight_a + weight_b
                reduction_factor = 1 - (corr * 0.3)
                
                new_a = weight_a * reduction_factor
                new_b = weight_b * reduction_factor
                
                if new_a + new_b > 0:
                    scale = combined / (new_a + new_b)
                    new_weights[strat_a] = new_a * scale
                    new_weights[strat_b] = new_b * scale
        
        rationale_parts = []
        for pair in high_corr_pairs[:3]:
            rationale_parts.append(
                f"{pair[0]}-{pair[1]}: {pair[2]:.2f}"
            )
        
        return RebalanceRecommendation(
            timestamp=datetime.utcnow(),
            recommendations=new_weights,
            rationale=f"Reduce exposure to high-correlation pairs: {', '.join(rationale_parts)}",
            high_correlation_pairs=high_corr_pairs,
        )
    
    def get_cumulative_returns(
        self,
        strategy_id: str,
        lookback_days: Optional[int] = None,
    ) -> Optional[float]:
        """Get cumulative return for a strategy over lookback period."""
        returns = self._strategy_returns.get(strategy_id)
        
        if returns is None:
            return None
        
        aligned_returns = returns.returns
        
        if lookback_days:
            cutoff = datetime.utcnow() - timedelta(days=lookback_days)
            ts = returns.timestamps
            
            start_idx = 0
            for i, t in enumerate(ts):
                if t >= cutoff:
                    start_idx = i
                    break
            
            aligned_returns = aligned_returns[start_idx:]
        
        if not aligned_returns:
            return None
        
        cumulative = np.cumprod(1 + np.array(aligned_returns))[-1] - 1
        return float(cumulative)
    
    def get_volatility(
        self,
        strategy_id: str,
        lookback_days: Optional[int] = None,
    ) -> Optional[float]:
        """Get annualized volatility for a strategy."""
        returns = self._strategy_returns.get(strategy_id)
        
        if returns is None:
            return None
        
        aligned_returns = returns.returns
        
        if lookback_days:
            cutoff = datetime.utcnow() - timedelta(days=lookback_days)
            ts = returns.timestamps
            
            start_idx = 0
            for i, t in enumerate(ts):
                if t >= cutoff:
                    start_idx = i
                    break
            
            aligned_returns = aligned_returns[start_idx:]
        
        if not aligned_returns:
            return None
        
        volatility = np.std(aligned_returns) * np.sqrt(252)
        return float(volatility)
    
    def get_correlation_summary(self) -> Dict:
        """Get summary of correlation analysis."""
        matrix = self.compute_correlation_matrix()
        
        if matrix is None:
            return {
                "strategies_count": len(self._strategy_returns),
                "has_sufficient_data": False,
            }
        
        high_pairs = self.get_high_correlation_pairs()
        
        return {
            "strategies_count": len(self._strategy_returns),
            "has_sufficient_data": True,
            "lookback_days": matrix.lookback_days,
            "high_correlation_pairs_count": len(high_pairs),
            "matrix_timestamp": matrix.timestamp.isoformat(),
            "strategies": [
                {
                    "id": sid,
                    "name": self._strategy_returns[sid].strategy_name,
                }
                for sid in matrix.strategies
            ],
        }