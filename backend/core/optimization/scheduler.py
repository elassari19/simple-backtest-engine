"""Optimization job scheduler and worker management."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from core.optimization.tasks import (
    OptimizationType,
    create_optimization_job,
    get_job_status,
    job_store,
    optimize_strategy,
    run_walkforward_validation,
)
from celery import group


@dataclass
class WorkerStatus:
    """Status of a worker node."""

    worker_id: str
    active_jobs: int
    max_jobs: int
    status: str
    last_heartbeat: datetime


class OptimizationScheduler:
    """Scheduler for managing distributed optimization jobs."""

    def __init__(self, max_concurrent_jobs: int = 10):
        self.max_concurrent_jobs = max_concurrent_jobs
        self.workers: dict[str, WorkerStatus] = {}
        self.active_jobs: dict[str, str] = {}

    async def submit_ga_optimization(
        self,
        strategy_id: str,
        param_ranges: dict[str, tuple[float, float]],
        objective: str = "sharpe",
        population_size: int = 50,
        generations: int = 100,
    ) -> str:
        """Submit genetic algorithm optimization job."""
        job_id = create_optimization_job(
            strategy_id=strategy_id,
            optimization_type=OptimizationType.GENETIC_ALGORITHM,
            params={
                "param_ranges": param_ranges,
                "objective": objective,
                "population_size": population_size,
                "generations": generations,
            },
        )

        task = optimize_strategy.apply_async(
            args=[job_id, strategy_id, param_ranges, objective, population_size, generations],
            task_id=job_id,
        )

        self.active_jobs[job_id] = task.id
        return job_id

    async def submit_walk_forward(
        self,
        strategy_id: str,
        param_ranges: dict[str, tuple[float, float]],
        train_size: float = 0.7,
        test_size: float = 0.3,
        step_size: float = 0.2,
    ) -> str:
        """Submit walk-forward validation job."""
        job_id = create_optimization_job(
            strategy_id=strategy_id,
            optimization_type=OptimizationType.WALK_FORWARD,
            params={
                "param_ranges": param_ranges,
                "train_size": train_size,
                "test_size": test_size,
                "step_size": step_size,
            },
        )

        task = run_walkforward_validation.apply_async(
            args=[job_id, strategy_id, param_ranges, train_size, test_size, step_size],
            task_id=job_id,
        )

        self.active_jobs[job_id] = task.id
        return job_id

    async def submit_batch_optimization(
        self,
        strategy_id: str,
        param_ranges: dict[str, tuple[float, float]],
        n_jobs: int = 4,
    ) -> list[str]:
        """Submit multiple optimization jobs in parallel."""
        job_ids = []
        for i in range(n_jobs):
            job_id = await self.submit_ga_optimization(
                strategy_id=strategy_id,
                param_ranges=param_ranges,
                population_size=25,
                generations=50,
            )
            job_ids.append(job_id)
        return job_ids

    async def get_job_result(self, job_id: str) -> Optional[dict]:
        """Get result of optimization job."""
        return get_job_status(job_id)

    async def cancel_job(self, job_id: str) -> bool:
        """Cancel a running optimization job."""
        if job_id in self.active_jobs:
            task_id = self.active_jobs[job_id]
            from backend.celery_app import celery_app

            celery_app.control.revoke(task_id, terminate=True)
            del self.active_jobs[job_id]

            if job_id in job_store:
                job_store[job_id].status = "cancelled"
            return True
        return False

    async def get_all_jobs(self) -> list[dict]:
        """Get all optimization jobs."""
        return [get_job_status(job_id) for job_id in job_store.keys()]

    async def cleanup_completed_jobs(self, max_age_hours: int = 24) -> int:
        """Remove completed jobs older than specified age."""
        cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
        to_remove = []

        for job_id, job in job_store.items():
            if job.status.value == "completed" and job.completed_at:
                if job.completed_at < cutoff:
                    to_remove.append(job_id)

        for job_id in to_remove:
            del job_store[job_id]
            if job_id in self.active_jobs:
                del self.active_jobs[job_id]

        return len(to_remove)