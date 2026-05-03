"""API endpoints for RL Allocator - Capital Allocation via Reinforcement Learning."""

from datetime import datetime
from typing import Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db, get_current_user
from ...core.rl_allocator import (
    RLConfig,
    RLAlgorithm,
    RLAllocatorAgent,
    AllocationCycle,
    create_rl_allocator,
)


router = APIRouter(prefix="/api/v1/rl-allocator", tags=["RL Allocator"])


class RLConfigRequest(BaseModel):
    """Request model for RL Allocator configuration."""
    algorithm: str = Field(default="ppo", pattern="^(ppo|contextual_bandit)$")
    action_dim: int = Field(default=10, ge=2, le=50)
    learning_rate: float = Field(default=3e-4, gt=0)
    gamma: float = Field(default=0.99, ge=0, le=1)
    reward_lambda: float = Field(default=2.0, gt=0)
    max_drawdown_threshold: float = Field(default=0.20, ge=0, le=1)
    checkpoint_dir: Optional[str] = None


class AllocationRequest(BaseModel):
    """Request model for capital allocation."""
    portfolio_metrics: Dict[str, float] = Field(
        default_factory=dict,
        description="Portfolio returns, drawdown, volatility, sharpe",
    )
    strategy_performance: Dict[str, Dict[str, float]] = Field(
        default_factory=dict,
        description="Per-strategy performance metrics",
    )
    market_features: Dict[str, float] = Field(
        default_factory=dict,
        description="Market regime, trend, volatility",
    )
    deterministic: bool = Field(default=False)


class AllocationResponse(BaseModel):
    """Response model for capital allocation."""
    allocation: Dict[str, float]
    top_strategies: List[tuple]
    state_metrics: Dict[str, float]
    timestamp: str


class RLTrainingRequest(BaseModel):
    """Request model for RL training."""
    episodes: int = Field(default=1000, ge=10, le=10000)
    batch_size: int = Field(default=64, ge=8, le=512)
    update_frequency: int = Field(default=100, ge=10, le=1000)


class RLTrainingResponse(BaseModel):
    """Response model for RL training."""
    job_id: str
    status: str
    estimated_duration_minutes: int


class CheckpointResponse(BaseModel):
    """Response model for checkpoint operations."""
    checkpoint_path: str
    episode_count: int
    update_count: int


class AllocationHistoryResponse(BaseModel):
    """Response model for allocation history."""
    history: List[Dict]
    total_count: int


_agents: Dict[str, RLAllocatorAgent] = {}
_allocation_cycles: Dict[str, AllocationCycle] = {}


def get_or_create_agent(workspace_id: str) -> RLAllocatorAgent:
    """Get existing agent or create new one for workspace."""
    if workspace_id not in _agents:
        config = RLConfig(
            checkpoint_dir=f"checkpoints/rl_allocator/{workspace_id}",
        )
        _agents[workspace_id] = create_rl_allocator(RLAlgorithm.PPO, **config.__dict__)
        _allocation_cycles[workspace_id] = AllocationCycle(
            agent=_agents[workspace_id],
        )
    
    return _agents[workspace_id]


@router.post("/allocate", response_model=AllocationResponse)
async def run_allocation(
    request: AllocationRequest,
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Run daily capital allocation using RL agent.
    
    This endpoint takes current portfolio metrics, strategy performance,
    and market features, and returns optimal capital allocation weights.
    """
    agent = get_or_create_agent(workspace_id)
    cycle = _allocation_cycles[workspace_id]
    
    if not agent._initialized_strategies:
        if request.strategy_performance:
            agent.set_strategies(list(request.strategy_performance.keys()))
    
    result = cycle.run_daily_allocation(
        portfolio_metrics=request.portfolio_metrics,
        strategy_performance=request.strategy_performance,
        market_features=request.market_features,
    )
    
    return AllocationResponse(
        allocation=result["allocation"],
        top_strategies=result["top_strategies"],
        state_metrics=result["state_metrics"],
        timestamp=datetime.utcnow().isoformat(),
    )


@router.post("/train", response_model=RLTrainingResponse)
async def start_training(
    request: RLTrainingRequest,
    background_tasks: BackgroundTasks,
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Start RL agent training."""
    import uuid
    
    job_id = str(uuid.uuid4())
    
    agent = get_or_create_agent(workspace_id)
    
    background_tasks.add_task(
        run_training_job,
        job_id,
        workspace_id,
        request.episodes,
        request.batch_size,
        request.update_frequency,
    )
    
    estimated_minutes = (request.episodes * 10) // 1000 + 1
    
    return RLTrainingResponse(
        job_id=job_id,
        status="started",
        estimated_duration_minutes=estimated_minutes,
    )


async def run_training_job(
    job_id: str,
    workspace_id: str,
    episodes: int,
    batch_size: int,
    update_frequency: int,
):
    """Background task for RL training."""
    agent = _agents.get(workspace_id)
    if agent is None:
        return
    
    for episode in range(episodes):
        state = agent.get_initial_state()
        
        state.portfolio_returns = state.portfolio_returns + np.random.randn(20) * 0.01
        state.portfolio_drawdown = abs(np.random.randn() * 0.05)
        state.portfolio_sharpe = np.random.randn() * 0.5
        state.market_regime = np.random.randint(0, 4)
        state.strategy_returns = np.random.randn(agent.action_dim) * 0.02
        
        allocation = agent.get_allocation(state, deterministic=False)
        
        reward_value = (
            np.random.randn() * 0.02
            - agent.config.reward_lambda * state.portfolio_drawdown
            - agent.config.reward_volatility_penalty * abs(np.random.randn() * 0.01)
        )
        
        agent.store_transition(state, allocation, reward_value, done=False)
        
        if (episode + 1) % update_frequency == 0:
            agent.update()
    
    agent.save_checkpoint()
    
    return {"status": "completed", "job_id": job_id}


@router.get("/checkpoint", response_model=CheckpointResponse)
async def get_checkpoint(
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Get current checkpoint info."""
    agent = get_or_create_agent(workspace_id)
    
    return CheckpointResponse(
        checkpoint_path=agent.config.checkpoint_dir,
        episode_count=agent.episode_count,
        update_count=agent.update_count,
    )


@router.post("/checkpoint/save")
async def save_checkpoint(
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Save current agent checkpoint."""
    agent = get_or_create_agent(workspace_id)
    path = agent.save_checkpoint()
    
    return {"status": "saved", "checkpoint_path": path}


@router.post("/checkpoint/load")
async def load_checkpoint(
    checkpoint_path: str,
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Load agent from checkpoint."""
    agent = get_or_create_agent(workspace_id)
    agent.load_checkpoint(checkpoint_path)
    
    return {"status": "loaded", "checkpoint_path": checkpoint_path}


@router.get("/history", response_model=AllocationHistoryResponse)
async def get_allocation_history(
    limit: int = 30,
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Get allocation history."""
    cycle = _allocation_cycles.get(workspace_id)
    
    if cycle is None:
        return AllocationHistoryResponse(history=[], total_count=0)
    
    history = cycle.get_allocation_history(limit)
    
    return AllocationHistoryResponse(
        history=history,
        total_count=len(history),
    )


@router.get("/config")
async def get_config(
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Get current RL allocator configuration."""
    agent = get_or_create_agent(workspace_id)
    config = agent.config
    
    return {
        "algorithm": config.algorithm.value,
        "action_dim": config.action_dim,
        "learning_rate": config.learning_rate,
        "gamma": config.gamma,
        "reward_lambda": config.reward_lambda,
        "reward_volatility_penalty": config.reward_volatility_penalty,
        "max_drawdown_threshold": config.max_drawdown_threshold,
        "episode_count": agent.episode_count,
        "update_count": agent.update_count,
    }


@router.post("/config")
async def update_config(
    config: RLConfigRequest,
    workspace_id: str = "default",
    user_id: UUID = Depends(get_current_user),
):
    """Update RL allocator configuration."""
    import numpy as np
    
    agent = get_or_create_agent(workspace_id)
    
    agent.config.algorithm = RLAlgorithm(config.algorithm)
    agent.config.action_dim = config.action_dim
    agent.config.learning_rate = config.learning_rate
    agent.config.gamma = config.gamma
    agent.config.reward_lambda = config.reward_lambda
    agent.config.max_drawdown_threshold = config.max_drawdown_threshold
    
    if config.checkpoint_dir:
        agent.config.checkpoint_dir = config.checkpoint_dir
    
    return {"status": "updated", "config": config.dict()}


import numpy as np