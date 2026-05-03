"""Reinforcement Learning Allocator - PPO/Contextual Bandit Agent for Capital Allocation.

This module implements:
- RL Agent architecture (PPO / Contextual Bandit)
- State vector and Action space (capital weights)
- Custom Reward Function: R = Return - λ*DD - ...
- Daily capital allocation cycle integration
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.distributions import Dirichlet


class RLAlgorithm(Enum):
    """RL Algorithm type."""
    PPO = "ppo"
    CONTEXTUAL_BANDIT = "contextual_bandit"


@dataclass
class RLConfig:
    """Configuration for RL Allocator."""
    algorithm: RLAlgorithm = RLAlgorithm.PPO
    state_dim: int = 50
    action_dim: int = 10  # Number of strategies/assets to allocate
    hidden_dims: List[int] = field(default_factory=lambda: [128, 64, 32])
    learning_rate: float = 3e-4
    gamma: float = 0.99  # Discount factor
    epsilon: float = 0.2  # PPO clip parameter
    value_coef: float = 0.5
    entropy_coef: float = 0.01
    lambda_: float = 0.95  # GAE lambda
    batch_size: int = 64
    update_epochs: int = 10
    reward_lambda: float = 2.0  # Penalty coefficient for drawdown
    reward_volatility_penalty: float = 0.1
    reward_correlation_penalty: float = 0.05
    max_drawdown_threshold: float = 0.20
    training_frequency: int = 100  # Update every N episodes
    checkpoint_dir: str = "checkpoints/rl_allocator"
    device: str = "cuda" if torch.cuda.is_available() else "cpu"


@dataclass
class AllocationState:
    """RL State vector representation.
    
    Features:
    - Portfolio metrics (returns, volatility, drawdown)
    - Market regime indicators
    - Strategy performance features
    - Risk metrics
    """
    portfolio_returns: np.ndarray = field(default_factory=lambda: np.zeros(20))
    portfolio_volatility: float = 0.0
    portfolio_drawdown: float = 0.0
    portfolio_sharpe: float = 0.0
    market_regime: int = 0  # 0=bull, 1=bear, 2=sideways, 3=volatile
    market_trend: float = 0.0
    market_volatility: float = 0.0
    strategy_returns: np.ndarray = field(default_factory=lambda: np.zeros(10))
    strategy_sharpes: np.ndarray = field(default_factory=lambda: np.zeros(10))
    strategy_drawdowns: np.ndarray = field(default_factory=lambda: np.zeros(10))
    strategy_correlations: np.ndarray = field(default_factory=lambda: np.zeros(100))
    risk_budget_remaining: float = 1.0
    day_of_week: int = 0
    time_of_day: int = 0
    
    def to_vector(self) -> np.ndarray:
        """Convert state to feature vector."""
        features = [
            self.portfolio_returns,
            [self.portfolio_volatility],
            [self.portfolio_drawdown],
            [self.portfolio_sharpe],
            [float(self.market_regime)],
            [self.market_trend],
            [self.market_volatility],
            self.strategy_returns,
            self.strategy_sharpes,
            self.strategy_drawdowns,
            self.strategy_correlations.flatten()[:20],  # Limit correlation features
            [self.risk_budget_remaining],
            [float(self.day_of_week)],
            [float(self.time_of_day)],
        ]
        
        flat_features = []
        for f in features:
            if isinstance(f, list):
                flat_features.extend(f)
            elif isinstance(f, np.ndarray):
                flat_features.extend(f.tolist())
            else:
                flat_features.append(f)
        
        return np.array(flat_features, dtype=np.float32)
    
    @property
    def dim(self) -> int:
        return len(self.to_vector())


@dataclass
class AllocationAction:
    """RL Action - capital allocation weights.
    
    Action is a probability distribution over N strategies/assets.
    We use Dirichlet distribution for valid probability weights (sum to 1).
    """
    weights: np.ndarray  # Must sum to 1.0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    def __post_init__(self):
        if not np.isclose(self.weights.sum(), 1.0, atol=1e-6):
            self.weights = self.weights / self.weights.sum()
    
    def to_dict(self, strategy_names: List[str]) -> Dict[str, float]:
        """Convert weights to strategy allocation dictionary."""
        return {name: float(weight) for name, weight in zip(strategy_names, self.weights)}
    
    def get_top_n(self, n: int, strategy_names: List[str]) -> List[Tuple[str, float]]:
        """Get top N strategies by allocation weight."""
        indices = np.argsort(self.weights)[::-1][:n]
        return [(strategy_names[i], float(self.weights[i])) for i in indices]


@dataclass
class AllocationReward:
    """Custom Reward Function.
    
    R = Return - λ*Drawdown - μ*Volatility - ν*CorrelationPenalty
    
    Components:
    - Return: Portfolio return over allocation period
    - Drawdown: Maximum drawdown penalty
    - Volatility: Volatility penalty
    - CorrelationPenalty: Penalty for correlated strategies
    """
    total_return: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    volatility: float = 0.0
    correlation_penalty: float = 0.0
    win_rate: float = 0.0
    
    def compute(
        self,
        lambda_dd: float = 2.0,
        lambda_vol: float = 0.1,
        lambda_corr: float = 0.05,
    ) -> float:
        """Compute final reward."""
        return (
            self.total_return
            - lambda_dd * self.max_drawdown
            - lambda_vol * self.volatility
            - lambda_corr * self.correlation_penalty
            + 0.1 * self.sharpe_ratio
        )


@dataclass
class AllocationEpisode:
    """Training episode (state, action, reward)."""
    state: AllocationState
    action: AllocationAction
    reward: AllocationReward
    next_state: Optional[AllocationState] = None
    done: bool = False


class PPONetwork(nn.Module):
    """PPO Actor-Critic Network for allocation."""
    
    def __init__(self, state_dim: int, action_dim: int, hidden_dims: List[int]):
        super().__init__()
        
        # Actor network (policy)
        actor_layers = []
        prev_dim = state_dim
        for hidden_dim in hidden_dims:
            actor_layers.extend([
                nn.Linear(prev_dim, hidden_dim),
                nn.ReLU(),
                nn.LayerNorm(hidden_dim),
            ])
            prev_dim = hidden_dim
        actor_layers.append(nn.Linear(prev_dim, action_dim))
        actor_layers.append(nn.Softmax(dim=-1))
        self.actor = nn.Sequential(*actor_layers)
        
        # Critic network (value function)
        critic_layers = []
        prev_dim = state_dim
        for hidden_dim in hidden_dims:
            critic_layers.extend([
                nn.Linear(prev_dim, hidden_dim),
                nn.ReLU(),
            ])
            prev_dim = hidden_dim
        critic_layers.append(nn.Linear(prev_dim, 1))
        self.critic = nn.Sequential(*critic_layers)
        
        # Log standard deviation for exploration
        self.log_std = nn.Parameter(torch.zeros(action_dim))
    
    def forward(self, state: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """Forward pass returns action probabilities and state value."""
        action_probs = self.actor(state)
        state_value = self.critic(state)
        return action_probs, state_value
    
    def get_action(self, state: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """Sample action from policy."""
        action_probs = self.actor(state)
        dist = torch.distributions.Categorical(action_probs)
        action = dist.sample()
        log_prob = dist.log_prob(action)
        return action, log_prob
    
    def evaluate_actions(
        self,
        states: torch.Tensor,
        actions: torch.Tensor,
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Evaluate actions for training."""
        action_probs = self.actor(states)
        dist = torch.distributions.Categorical(action_probs)
        log_probs = dist.log_prob(actions)
        entropy = dist.entropy()
        state_values = self.critic(states).squeeze()
        return log_probs, entropy, state_values


class RolloutBuffer:
    """Experience replay buffer for PPO."""
    
    def __init__(self, state_dim: int, action_dim: int, buffer_size: int = 10000):
        self.state_dim = state_dim
        self.action_dim = action_dim
        self.buffer_size = buffer_size
        
        self.states = np.zeros((buffer_size, state_dim), dtype=np.float32)
        self.actions = np.zeros((buffer_size, action_dim), dtype=np.float32)
        self.rewards = np.zeros(buffer_size, dtype=np.float32)
        self.values = np.zeros(buffer_size, dtype=np.float32)
        self.log_probs = np.zeros(buffer_size, dtype=np.float32)
        self.dones = np.zeros(buffer_size, dtype=np.float32)
        
        self.returns = np.zeros(buffer_size, dtype=np.float32)
        self.advantages = np.zeros(buffer_size, dtype=np.float32)
        
        self.pointer = 0
        self.size = 0
    
    def add(
        self,
        state: np.ndarray,
        action: np.ndarray,
        reward: float,
        value: float,
        log_prob: float,
        done: bool,
    ) -> None:
        """Add experience to buffer."""
        self.states[self.pointer] = state
        self.actions[self.pointer] = action
        self.rewards[self.pointer] = reward
        self.values[self.pointer] = value
        self.log_probs[self.pointer] = log_prob
        self.dones[self.pointer] = float(done)
        
        self.pointer = (self.pointer + 1) % self.buffer_size
        self.size = min(self.size + 1, self.buffer_size)
    
    def compute_returns_and_advantages(
        self,
        gamma: float = 0.99,
        lambda_: float = 0.95,
        last_values: float = 0.0,
    ) -> None:
        """Compute returns and advantages using GAE."""
        advantages = np.zeros(self.size, dtype=np.float32)
        last_advantage = 0.0
        
        for t in reversed(range(self.size)):
            if t == self.size - 1:
                next_value = last_values
            else:
                next_value = self.values[t + 1]
            
            delta = self.rewards[t] + gamma * next_value * (1 - self.dones[t]) - self.values[t]
            advantages[t] = last_advantage = delta + gamma * lambda_ * (1 - self.dones[t]) * last_advantage
        
        self.advantages = advantages[:self.size]
        self.returns = advantages[:self.size] + self.values[:self.size]
    
    def get_batches(
        self,
        batch_size: int,
    ) -> List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
        """Get random batches for training."""
        indices = np.random.permutation(self.size)
        batches = []
        
        for i in range(0, self.size, batch_size):
            batch_indices = indices[i:i + batch_size]
            batch = (
                self.states[batch_indices],
                self.actions[batch_indices],
                self.returns[batch_indices],
                self.advantages[batch_indices],
            )
            batches.append(batch)
        
        return batches


class RLAllocatorAgent:
    """RL Allocator Agent implementing PPO for capital allocation.
    
    Features:
    - Contextual Bandit / PPO architecture
    - State vector: portfolio metrics, market regime, strategy features
    - Action: Dirichlet distribution over strategies (capital weights)
    - Custom reward: Return - λ*DD - μ*Vol - ν*Correlation
    """
    
    def __init__(self, config: RLConfig):
        self.config = config
        self.device = torch.device(config.device)
        
        self.state_dim = config.state_dim
        self.action_dim = config.action_dim
        
        self.policy = PPONetwork(
            state_dim=self.state_dim,
            action_dim=self.action_dim,
            hidden_dims=config.hidden_dims,
        ).to(self.device)
        
        self.optimizer = optim.Adam(self.policy.parameters(), lr=config.learning_rate)
        
        self.buffer = RolloutBuffer(
            state_dim=self.state_dim,
            action_dim=self.action_dim,
            buffer_size=10000,
        )
        
        self.episode_count = 0
        self.update_count = 0
        
        Path(config.checkpoint_dir).mkdir(parents=True, exist_ok=True)
        
        self._initialized_strategies: List[str] = []
    
    def set_strategies(self, strategy_names: List[str]) -> None:
        """Set the list of strategies for allocation."""
        self._initialized_strategies = strategy_names
        self.action_dim = len(strategy_names)
    
    def get_initial_state(self) -> AllocationState:
        """Get initial state for new allocation cycle."""
        return AllocationState(
            portfolio_returns=np.zeros(20),
            strategy_returns=np.zeros(self.action_dim),
            strategy_sharpes=np.zeros(self.action_dim),
            strategy_drawdowns=np.zeros(self.action_dim),
            strategy_correlations=np.zeros(self.action_dim ** 2),
        )
    
    def get_allocation(
        self,
        state: AllocationState,
        deterministic: bool = False,
    ) -> AllocationAction:
        """Get allocation action from state.
        
        Args:
            state: Current allocation state
            deterministic: If True, use policy mean; else sample
            
        Returns:
            AllocationAction with capital weights
        """
        state_vec = state.to_vector()
        state_tensor = torch.FloatTensor(state_vec).unsqueeze(0).to(self.device)
        
        self.policy.eval()
        with torch.no_grad():
            action_probs = self.policy.actor(state_tensor).cpu().numpy().flatten()
        
        if deterministic:
            weights = action_probs
        else:
            # Add small noise for exploration
            noise = np.random.dirichlet(np.ones(self.action_dim) * 0.1)
            weights = 0.9 * action_probs + 0.1 * noise
            weights = weights / weights.sum()
        
        return AllocationAction(weights=weights)
    
    def compute_reward(
        self,
        episode: AllocationEpisode,
    ) -> float:
        """Compute reward for an episode.
        
        R = Return - λ*DD - μ*Vol - ν*Correlation
        """
        reward_obj = episode.reward
        return reward_obj.compute(
            lambda_dd=self.config.reward_lambda,
            lambda_vol=self.config.reward_volatility_penalty,
            lambda_corr=self.config.reward_correlation_penalty,
        )
    
    def store_transition(
        self,
        state: AllocationState,
        action: AllocationAction,
        reward: float,
        done: bool,
    ) -> None:
        """Store transition in buffer."""
        state_vec = state.to_vector()
        
        state_tensor = torch.FloatTensor(state_vec).unsqueeze(0).to(self.device)
        with torch.no_grad():
            action_tensor = torch.LongTensor([np.argmax(action.weights)])
            _, _, value = self.policy.evaluate_actions(state_tensor, action_tensor)
            value = value.item()
            
            action_probs = self.policy.actor(state_tensor).cpu().numpy().flatten()
            log_prob = np.log(action_probs[np.argmax(action.weights)] + 1e-8)
        
        self.buffer.add(
            state=state_vec,
            action=action.weights,
            reward=reward,
            value=value,
            log_prob=log_prob,
            done=done,
        )
        
        self.episode_count += 1
    
    def update(self) -> Dict[str, float]:
        """Update policy using PPO."""
        if self.buffer.size < self.config.batch_size:
            return {"status": "insufficient_data"}
        
        self.buffer.compute_returns_and_advantages(
            gamma=self.config.gamma,
            lambda_=self.config.lambda_,
        )
        
        self.policy.train()
        metrics = {"policy_loss": 0.0, "value_loss": 0.0, "entropy": 0.0}
        
        batches = self.buffer.get_batches(self.config.batch_size)
        
        for _ in range(self.config.update_epochs):
            for states, actions, returns, advantages in batches:
                states = torch.FloatTensor(states).to(self.device)
                actions = torch.LongTensor(np.argmax(actions, axis=1)).to(self.device)
                returns = torch.FloatTensor(returns).to(self.device)
                advantages = torch.FloatTensor(advantages).to(self.device)
                
                advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)
                
                log_probs, entropy, values = self.policy.evaluate_actions(states, actions)
                
                ratio = torch.exp(log_probs - torch.FloatTensor(
                    self.buffer.log_probs[:len(states)]
                ).to(self.device))
                
                surr1 = ratio * advantages
                surr2 = torch.clamp(
                    ratio,
                    1 - self.config.epsilon,
                    1 + self.config.epsilon,
                ) * advantages
                
                policy_loss = -torch.min(surr1, surr2).mean()
                value_loss = nn.functional.mse_loss(values, returns)
                entropy_loss = -entropy.mean()
                
                total_loss = (
                    policy_loss
                    + self.config.value_coef * value_loss
                    + self.config.entropy_coef * entropy_loss
                )
                
                self.optimizer.zero_grad()
                total_loss.backward()
                torch.nn.utils.clip_grad_norm_(self.policy.parameters(), 0.5)
                self.optimizer.step()
                
                metrics["policy_loss"] += policy_loss.item()
                metrics["value_loss"] += value_loss.item()
                metrics["entropy"] += entropy.mean().item()
        
        for key in metrics:
            metrics[key] /= self.config.update_epochs
        
        self.update_count += 1
        return metrics
    
    def save_checkpoint(self, path: Optional[str] = None) -> str:
        """Save model checkpoint."""
        if path is None:
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            path = f"{self.config.checkpoint_dir}/checkpoint_{timestamp}.pt"
        
        checkpoint = {
            "policy_state_dict": self.policy.state_dict(),
            "optimizer_state_dict": self.optimizer.state_dict(),
            "episode_count": self.episode_count,
            "update_count": self.update_count,
            "config": self.config.__dict__,
        }
        
        torch.save(checkpoint, path)
        return path
    
    def load_checkpoint(self, path: str) -> None:
        """Load model checkpoint."""
        checkpoint = torch.load(path, map_location=self.device)
        self.policy.load_state_dict(checkpoint["policy_state_dict"])
        self.optimizer.load_state_dict(checkpoint["optimizer_state_dict"])
        self.episode_count = checkpoint.get("episode_count", 0)
        self.update_count = checkpoint.get("update_count", 0)


class AllocationCycle:
    """Daily capital allocation cycle manager."""
    
    def __init__(
        self,
        agent: RLAllocatorAgent,
        risk_manager: Optional[Any] = None,
    ):
        self.agent = agent
        self.risk_manager = risk_manager
        self.current_allocation: Optional[AllocationAction] = None
        self.allocation_history: List[Dict[str, Any]] = []
        self.pending_allocations: Dict[str, float] = {}
    
    def run_daily_allocation(
        self,
        portfolio_metrics: Dict[str, Any],
        strategy_performance: Dict[str, Dict[str, Any]],
        market_features: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Run daily capital allocation cycle.
        
        Args:
            portfolio_metrics: Portfolio returns, drawdown, volatility, sharpe
            strategy_performance: Per-strategy performance metrics
            market_features: Market regime, trend, volatility
            
        Returns:
            Dictionary with allocation decisions
        """
        state = self._build_state(portfolio_metrics, strategy_performance, market_features)
        
        allocation = self.agent.get_allocation(state, deterministic=False)
        
        if self.risk_manager is not None:
            allocation = self._apply_risk_constraints(allocation, portfolio_metrics)
        
        self.current_allocation = allocation
        self._record_allocation(state, allocation)
        
        return {
            "allocation": allocation.to_dict(self.agent._initialized_strategies),
            "top_strategies": allocation.get_top_n(3, self.agent._initialized_strategies),
            "state_metrics": {
                "portfolio_return": portfolio_metrics.get("total_return", 0),
                "portfolio_drawdown": portfolio_metrics.get("drawdown", 0),
                "market_regime": state.market_regime,
            },
        }
    
    def _build_state(
        self,
        portfolio_metrics: Dict[str, Any],
        strategy_performance: Dict[str, Dict[str, Any]],
        market_features: Dict[str, Any],
    ) -> AllocationState:
        """Build allocation state from metrics."""
        strategy_names = list(strategy_performance.keys())
        
        if len(strategy_names) != self.agent.action_dim:
            self.agent.set_strategies(strategy_names)
        
        returns = np.array([
            strategy_performance.get(s, {}).get("return", 0) for s in strategy_names
        ])
        
        sharpes = np.array([
            strategy_performance.get(s, {}).get("sharpe", 0) for s in strategy_names
        ])
        
        drawdowns = np.array([
            strategy_performance.get(s, {}).get("drawdown", 0) for s in strategy_names
        ])
        
        return AllocationState(
            portfolio_returns=portfolio_metrics.get("returns", np.zeros(20)),
            portfolio_volatility=portfolio_metrics.get("volatility", 0),
            portfolio_drawdown=portfolio_metrics.get("drawdown", 0),
            portfolio_sharpe=portfolio_metrics.get("sharpe", 0),
            market_regime=market_features.get("regime", 0),
            market_trend=market_features.get("trend", 0),
            market_volatility=market_features.get("volatility", 0),
            strategy_returns=returns,
            strategy_sharpes=sharpes,
            strategy_drawdowns=drawdowns,
            risk_budget_remaining=portfolio_metrics.get("risk_budget", 1.0),
            day_of_week=datetime.utcnow().weekday(),
            time_of_day=datetime.utcnow().hour,
        )
    
    def _apply_risk_constraints(
        self,
        allocation: AllocationAction,
        portfolio_metrics: Dict[str, Any],
    ) -> AllocationAction:
        """Apply risk constraints to allocation."""
        current_dd = portfolio_metrics.get("drawdown", 0)
        
        if current_dd > self.agent.config.max_drawdown_threshold:
            scale_factor = 1 - min((current_dd - self.agent.config.max_drawdown_threshold) / 0.1, 0.5)
            new_weights = allocation.weights * scale_factor
            new_weights[0] += (1 - new_weights.sum())
            allocation = AllocationAction(weights=new_weights)
        
        return allocation
    
    def _record_allocation(
        self,
        state: AllocationState,
        allocation: AllocationAction,
    ) -> None:
        """Record allocation for history."""
        self.allocation_history.append({
            "timestamp": datetime.utcnow().isoformat(),
            "state": {
                "portfolio_drawdown": state.portfolio_drawdown,
                "portfolio_sharpe": state.portfolio_sharpe,
                "market_regime": state.market_regime,
            },
            "allocation": allocation.to_dict(self.agent._initialized_strategies),
        })
    
    def get_allocation_history(
        self,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """Get recent allocation history."""
        return self.allocation_history[-limit:]


class ContextualBanditAgent(RLAllocatorAgent):
    """Contextual Bandit variant for faster online learning.
    
    Uses Thompson Sampling with linear reward model.
    Suitable for faster adaptation to changing market conditions.
    """
    
    def __init__(self, config: RLConfig):
        super().__init__(config)
        
        self.beta_prior = 1.0
        self.rewards_history: Dict[int, List[float]] = {
            i: [] for i in range(config.action_dim)
        }
        
        self.arm_features: Dict[int, np.ndarray] = {}
    
    def select_arm(
        self,
        context: np.ndarray,
    ) -> int:
        """Thompson Sampling arm selection."""
        samples = []
        
        for arm in range(self.action_dim):
            if arm in self.rewards_history and len(self.rewards_history[arm]) > 0:
                rewards = np.array(self.rewards_history[arm])
                alpha = self.beta_prior + rewards.sum()
                beta = self.beta_prior + (1 - rewards).sum()
                sample = np.random.beta(alpha, beta)
            else:
                sample = np.random.beta(1.0, 1.0)
            
            samples.append(sample)
        
        return int(np.argmax(samples))
    
    def update_arm_reward(
        self,
        arm: int,
        reward: float,
    ) -> None:
        """Update reward history for an arm."""
        self.rewards_history[arm].append(reward)
        
        if len(self.rewards_history[arm]) > 1000:
            self.rewards_history[arm] = self.rewards_history[arm][-1000:]


def create_rl_allocator(
    algorithm: RLAlgorithm = RLAlgorithm.PPO,
    **kwargs,
) -> RLAllocatorAgent:
    """Factory function to create RL allocator."""
    config = RLConfig(
        algorithm=algorithm,
        **{k: v for k, v in kwargs.items() if k in RLConfig.__dataclass_fields__},
    )
    
    if algorithm == RLAlgorithm.CONTEXTUAL_BANDIT:
        return ContextualBanditAgent(config)
    
    return RLAllocatorAgent(config)