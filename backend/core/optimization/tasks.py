"""Celery tasks for distributed optimization jobs."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from celery import Task
from pydantic import BaseModel

from core.optimization.ga import GeneticAlgorithm, GAConfig, GAParams
from core.optimization.walkforward import WalkForwardValidator, WalkForwardConfig

from backend.celery_app import celery_app


class OptimizationStatus(str, Enum):
    """Status of optimization job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class OptimizationType(str, Enum):
    """Type of optimization job."""

    GENETIC_ALGORITHM = "genetic_algorithm"
    WALK_FORWARD = "walk_forward"
    GRID_SEARCH = "grid_search"


@dataclass
class OptimizationJob:
    """Represents an optimization job."""

    job_id: str
    strategy_id: str
    optimization_type: OptimizationType
    status: OptimizationStatus
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    params: dict[str, Any] = field(default_factory=dict)
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    progress: float = 0.0


job_store: dict[str, OptimizationJob] = {}


class OptimizationTask(Task):
    """Base class for optimization tasks."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle task failure."""
        job_id = args[0] if args else kwargs.get("job_id")
        if job_id and job_id in job_store:
            job_store[job_id].status = OptimizationStatus.FAILED
            job_store[job_id].error = str(exc)


@celery_app.task(bind=True, base=OptimizationTask)
def optimize_strategy(
    self,
    job_id: str,
    strategy_code: str,
    param_ranges: dict[str, tuple[float, float]],
    objective: str = "sharpe",
    population_size: int = 50,
    generations: int = 100,
) -> dict[str, Any]:
    """Run genetic algorithm optimization for strategy parameters."""
    job = job_store.get(job_id)
    if not job:
        job = OptimizationJob(
            job_id=job_id,
            strategy_id=strategy_code,
            optimization_type=OptimizationType.GENETIC_ALGORITHM,
            status=OptimizationStatus.RUNNING,
            started_at=datetime.utcnow(),
        )
        job_store[job_id] = job

    job.status = OptimizationStatus.RUNNING
    job.started_at = datetime.utcnow()

    def fitness_function(params: dict[str, float]) -> float:
        """Mock fitness function - in production would run backtest."""
        self.update_state(
            state="PROGRESS",
            meta={"progress": params.get("_progress", 0), "status": "evaluating"},
        )
        sharpe = (params.get("fast_ema", 10) / params.get("slow_ema", 30)) * 2
        return sharpe

    config = GAConfig(
        population_size=population_size,
        generations=generations,
        param_ranges=param_ranges,
        objective=objective,
        minimize=False,
    )

    ga = GeneticAlgorithm(config, fitness_function)
    best_params = ga.run()

    job.status = OptimizationStatus.COMPLETED
    job.completed_at = datetime.utcnow()
    job.progress = 1.0
    job.result = {
        "best_params": best_params.values,
        "best_fitness": best_params.fitness,
        "history": ga.get_history(),
    }

    return job.result


@celery_app.task(bind=True, base=OptimizationTask)
def run_walkforward_validation(
    self,
    job_id: str,
    strategy_code: str,
    param_ranges: dict[str, tuple[float, float]],
    train_size: float = 0.7,
    test_size: float = 0.3,
    step_size: float = 0.2,
) -> dict[str, Any]:
    """Run walk-forward validation for strategy."""
    job = job_store.get(job_id)
    if not job:
        job = OptimizationJob(
            job_id=job_id,
            strategy_id=strategy_code,
            optimization_type=OptimizationType.WALK_FORWARD,
            status=OptimizationStatus.RUNNING,
            started_at=datetime.utcnow(),
        )
        job_store[job_id] = job

    job.status = OptimizationStatus.RUNNING
    job.started_at = datetime.utcnow()

    def mock_optimize(params: dict, data: list) -> dict[str, float]:
        """Mock optimization function."""
        return {k: (v[0] + v[1]) / 2 for k, v in param_ranges.items()}

    def mock_backtest(params: dict, data: list) -> dict[str, float]:
        """Mock backtest function."""
        return {
            "sharpe": 1.5,
            "total_return": 0.25,
            "max_drawdown": -0.1,
            "win_rate": 0.6,
            "trade_count": 50,
        }

    config = WalkForwardConfig(
        train_size=train_size,
        test_size=test_size,
        step_size=step_size,
        param_ranges=param_ranges,
    )

    validator = WalkForwardValidator(config, mock_optimize, mock_backtest)

    mock_data = [{"close": i} for i in range(1000)]
    result = validator.run(mock_data)

    job.status = OptimizationStatus.COMPLETED
    job.completed_at = datetime.utcnow()
    job.progress = 1.0
    job.result = {
        "avg_test_sharpe": result.avg_test_sharpe,
        "avg_test_return": result.avg_test_return,
        "avg_test_drawdown": result.avg_test_drawdown,
        "stability_score": result.stability_score,
        "windows": len(result.windows),
    }

    return job.result


def get_job_status(job_id: str) -> Optional[dict]:
    """Get current status of optimization job."""
    job = job_store.get(job_id)
    if not job:
        return None

    return {
        "job_id": job.job_id,
        "status": job.status.value,
        "progress": job.progress,
        "result": job.result,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


def create_optimization_job(
    strategy_id: str,
    optimization_type: OptimizationType,
    params: dict,
) -> str:
    """Create new optimization job."""
    job_id = str(uuid.uuid4())
    job = OptimizationJob(
        job_id=job_id,
        strategy_id=strategy_id,
        optimization_type=optimization_type,
        status=OptimizationStatus.PENDING,
        params=params,
    )
    job_store[job_id] = job
    return job_id