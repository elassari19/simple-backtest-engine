"""RL Training and Inference Pipeline.

This module provides:
- Episodic training pipeline for RL allocator
- Offline backtest-based training
- Online inference service
- Integration with daily allocation cycle
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .agent import (
    RLConfig,
    RLAlgorithm,
    RLAllocatorAgent,
    AllocationState,
    AllocationAction,
    AllocationReward,
    AllocationEpisode,
    AllocationCycle,
    create_rl_allocator,
)

logger = logging.getLogger(__name__)


@dataclass
class TrainingConfig:
    """Configuration for RL training pipeline."""
    num_episodes: int = 1000
    episode_length_days: int = 30
    batch_size: int = 64
    update_frequency: int = 100
    eval_frequency: int = 500
    checkpoint_frequency: int = 1000
    warmup_episodes: int = 100
    target_metrics: Dict[str, float] = field(default_factory=lambda: {
        "sharpe_ratio": 1.5,
        "max_drawdown": 0.15,
        "total_return": 0.20,
    })


@dataclass
class BacktestData:
    """Container for backtest data for training."""
    dates: List[datetime]
    portfolio_returns: np.ndarray
    portfolio_equity: np.ndarray
    drawdowns: np.ndarray
    volatilities: np.ndarray
    strategy_returns: Dict[str, np.ndarray]
    market_features: Dict[str, np.ndarray]


class RLTrainingPipeline:
    """Training pipeline for RL Allocator using historical backtest data."""
    
    def __init__(
        self,
        agent: RLAllocatorAgent,
        config: TrainingConfig = TrainingConfig(),
    ):
        self.agent = agent
        self.config = config
        self.episode_history: List[Dict[str, Any]] = []
        self.eval_history: List[Dict[str, Any]] = []
    
    def prepare_backtest_data(
        self,
        trades: List[Dict],
        equity_curve: List[float],
        metrics: Dict[str, Any],
    ) -> BacktestData:
        """Convert backtest results to training data format."""
        dates = [datetime.utcnow() - timedelta(days=i) for i in range(len(equity_curve))]
        
        returns = np.diff(equity_curve) / equity_curve[:-1]
        returns = np.concatenate([[0], returns])
        
        equity = np.array(equity_curve)
        peak = np.maximum.accumulate(equity)
        drawdowns = (peak - equity) / peak
        
        volatilities = pd.Series(returns).rolling(20).std().fillna(0).values
        
        return BacktestData(
            dates=dates,
            portfolio_returns=returns,
            portfolio_equity=equity,
            drawdowns=drawdowns,
            volatilities=volatilities,
            strategy_returns={},
            market_features={
                "regime": np.random.randint(0, 4, len(dates)),
                "trend": np.cumsum(returns),
            },
        )
    
    def generate_episode(
        self,
        data: BacktestData,
        start_idx: int,
    ) -> List[AllocationEpisode]:
        """Generate a single training episode."""
        episodes = []
        
        end_idx = min(
            start_idx + self.config.episode_length_days * 24,
            len(data.dates) - 1,
        )
        
        for idx in range(start_idx, end_idx):
            state = AllocationState(
                portfolio_returns=data.portfolio_returns[max(0, idx-20):idx],
                portfolio_volatility=data.volatilities[idx] if idx < len(data.volatilities) else 0,
                portfolio_drawdown=data.drawdowns[idx] if idx < len(data.drawdowns) else 0,
                portfolio_sharpe=self._compute_sharpe(data.portfolio_returns[:idx]),
                market_regime=int(data.market_features["regime"][idx]),
                market_trend=data.market_features["trend"][idx] if idx < len(data.market_features["trend"]) else 0,
                strategy_returns=np.zeros(self.agent.action_dim),
                strategy_sharpes=np.zeros(self.agent.action_dim),
                strategy_drawdowns=np.zeros(self.agent.action_dim),
            )
            
            action = self.agent.get_allocation(state, deterministic=False)
            
            next_idx = idx + 1
            reward = AllocationReward(
                total_return=data.portfolio_returns[next_idx] if next_idx < len(data.portfolio_returns) else 0,
                max_drawdown=data.drawdowns[next_idx] if next_idx < len(data.drawdowns) else 0,
                volatility=data.volatilities[next_idx] if next_idx < len(data.volatilities) else 0,
            )
            
            next_state = AllocationState(
                portfolio_returns=data.portfolio_returns[max(0, next_idx-20):next_idx],
                portfolio_volatility=data.volatilities[next_idx] if next_idx < len(data.volatilities) else 0,
                portfolio_drawdown=data.drawdowns[next_idx] if next_idx < len(data.drawdowns) else 0,
            )
            
            done = idx == end_idx - 1
            
            episode = AllocationEpisode(
                state=state,
                action=action,
                reward=reward,
                next_state=next_state,
                done=done,
            )
            
            episodes.append(episode)
        
        return episodes
    
    def _compute_sharpe(self, returns: np.ndarray, periods_per_year: int = 365 * 24) -> float:
        """Compute Sharpe ratio from returns."""
        if len(returns) < 2 or returns.std() == 0:
            return 0.0
        
        mean_return = returns.mean()
        std_return = returns.std()
        
        sharpe = (mean_return / std_return) * np.sqrt(periods_per_year)
        return float(sharpe)
    
    def train(
        self,
        data: BacktestData,
        eval_data: Optional[BacktestData] = None,
        progress_callback: Optional[callable] = None,
    ) -> Dict[str, Any]:
        """Run full training pipeline."""
        logger.info(f"Starting RL training for {self.config.num_episodes} episodes")
        
        episode_length = self.config.episode_length_days * 24
        
        for episode_idx in range(self.config.num_episodes):
            start_idx = np.random.randint(
                0,
                max(1, len(data.dates) - episode_length),
            )
            
            episodes = self.generate_episode(data, start_idx)
            
            for ep in episodes:
                reward_value = self.agent.compute_reward(ep)
                self.agent.store_transition(
                    ep.state,
                    ep.action,
                    reward_value,
                    ep.done,
                )
            
            self.episode_history.append({
                "episode": episode_idx,
                "start_idx": start_idx,
                "num_steps": len(episodes),
                "timestamp": datetime.utcnow().isoformat(),
            })
            
            if (episode_idx + 1) % self.config.update_frequency == 0:
                metrics = self.agent.update()
                
                logger.info(
                    f"Episode {episode_idx + 1}/{self.config.num_episodes} - "
                    f"Policy Loss: {metrics.get('policy_loss', 0):.4f}"
                )
            
            if (episode_idx + 1) % self.config.checkpoint_frequency == 0:
                self.agent.save_checkpoint()
            
            if eval_data and (episode_idx + 1) % self.config.eval_frequency == 0:
                eval_metrics = self._evaluate(eval_data)
                self.eval_history.append(eval_metrics)
                
                if progress_callback:
                    progress_callback(episode_idx, eval_metrics)
            
            if progress_callback and episode_idx % 10 == 0:
                progress_callback(episode_idx, {"progress": episode_idx / self.config.num_episodes})
        
        return {
            "status": "completed",
            "total_episodes": self.config.num_episodes,
            "episode_history": self.episode_history,
            "eval_history": self.eval_history,
            "final_metrics": self.eval_history[-1] if self.eval_history else {},
        }
    
    def _evaluate(self, eval_data: BacktestData) -> Dict[str, Any]:
        """Evaluate agent on held-out data."""
        all_allocations = []
        episode_length = self.config.episode_length_days * 24
        
        for start_idx in range(0, len(eval_data.dates) - episode_length, episode_length):
            episodes = self.generate_episode(eval_data, start_idx)
            
            deterministic_allocations = [
                self.agent.get_allocation(ep.state, deterministic=True)
                for ep in episodes
            ]
            
            all_allocations.extend(deterministic_allocations)
        
        if not all_allocations:
            return {"status": "no_evaluations"}
        
        returns = eval_data.portfolio_returns
        sharpe = self._compute_sharpe(returns)
        max_dd = eval_data.drawdowns.max()
        
        return {
            "sharpe_ratio": sharpe,
            "max_drawdown": float(max_dd),
            "total_return": float(returns.sum()),
            "num_allocations": len(all_allocations),
        }
    
    def export_episodes(self, path: str) -> None:
        """Export episode history to JSON."""
        with open(path, "w") as f:
            json.dump(self.episode_history, f, indent=2)
        
        logger.info(f"Exported {len(self.episode_history)} episodes to {path}")


class RLInferenceService:
    """Online inference service for real-time allocation."""
    
    def __init__(
        self,
        agent: RLAllocatorAgent,
        allocation_cycle: AllocationCycle,
    ):
        self.agent = agent
        self.allocation_cycle = allocation_cycle
        self.last_allocation_time: Optional[datetime] = None
        self.allocation_cooldown = timedelta(hours=1)
    
    def should_reallocate(self) -> bool:
        """Check if reallocation should be triggered."""
        if self.last_allocation_time is None:
            return True
        
        return datetime.utcnow() - self.last_allocation_time > self.allocation_cooldown
    
    def reallocate(
        self,
        portfolio_metrics: Dict[str, Any],
        strategy_performance: Dict[str, Dict[str, Any]],
        market_features: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Run reallocation if conditions are met."""
        if not self.should_reallocate():
            return {
                "status": "skipped",
                "reason": "cooldown",
                "next_allocation": (
                    self.last_allocation_time + self.allocation_cooldown
                    if self.last_allocation_time else None
                ),
            }
        
        result = self.allocation_cycle.run_daily_allocation(
            portfolio_metrics=portfolio_metrics,
            strategy_performance=strategy_performance,
            market_features=market_features,
        )
        
        self.last_allocation_time = datetime.utcnow()
        
        return {
            "status": "allocated",
            "allocation": result["allocation"],
            "timestamp": self.last_allocation_time.isoformat(),
        }
    
    def get_current_allocation(self) -> Optional[Dict[str, float]]:
        """Get current allocation weights."""
        if self.allocation_cycle.current_allocation:
            return self.allocation_cycle.current_allocation.to_dict(
                self.agent._initialized_strategies
            )
        return None
    
    def get_allocation_explanation(self) -> Dict[str, Any]:
        """Generate explanation for current allocation."""
        if not self.allocation_cycle.current_allocation:
            return {"status": "no_allocation"}
        
        allocation = self.allocation_cycle.current_allocation
        strategy_names = self.agent._initialized_strategies
        
        top_strategies = allocation.get_top_n(3, strategy_names)
        
        return {
            "top_strategies": [
                {"name": name, "weight": weight}
                for name, weight in top_strategies
            ],
            "is_diversified": len(top_strategies) >= 3 and top_strategies[2][1] > 0.1,
            "concentration": top_strategies[0][1] if top_strategies else 0,
        }


def create_training_pipeline(
    workspace_id: str,
    algorithm: RLAlgorithm = RLAlgorithm.PPO,
    **config_kwargs,
) -> Tuple[RLTrainingPipeline, RLAllocatorAgent]:
    """Factory function to create training pipeline."""
    rl_config = RLConfig(
        algorithm=algorithm,
        checkpoint_dir=f"checkpoints/rl_allocator/{workspace_id}",
        **{k: v for k, v in config_kwargs.items()},
    )
    
    agent = create_rl_allocator(algorithm, **rl_config.__dict__)
    training_config = TrainingConfig(**config_kwargs.get("training", {}))
    
    pipeline = RLTrainingPipeline(agent=agent, config=training_config)
    
    return pipeline, agent