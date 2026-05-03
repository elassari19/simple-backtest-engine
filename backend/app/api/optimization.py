"""Optimization API endpoints."""

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from core.optimization.scheduler import OptimizationScheduler
from core.optimization.tasks import OptimizationType

router = APIRouter(prefix="/api/v1/optimization", tags=["optimization"])

scheduler = OptimizationScheduler()


class GAOptimizationRequest(BaseModel):
    """Request for genetic algorithm optimization."""

    strategy_id: str
    param_ranges: dict[str, list[float]]
    objective: str = "sharpe"
    population_size: int = 50
    generations: int = 100


class WalkForwardRequest(BaseModel):
    """Request for walk-forward validation."""

    strategy_id: str
    param_ranges: dict[str, list[float]]
    train_size: float = 0.7
    test_size: float = 0.3
    step_size: float = 0.2


class JobStatusResponse(BaseModel):
    """Response for job status."""

    job_id: str
    status: str
    progress: float
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


@router.post("/ga", response_model=JobStatusResponse)
async def submit_ga_optimization(request: GAOptimizationRequest):
    """Submit genetic algorithm optimization job."""
    param_ranges = {k: (v[0], v[1]) for k, v in request.param_ranges.items()}

    job_id = await scheduler.submit_ga_optimization(
        strategy_id=request.strategy_id,
        param_ranges=param_ranges,
        objective=request.objective,
        population_size=request.population_size,
        generations=request.generations,
    )

    status = await scheduler.get_job_result(job_id)
    return JobStatusResponse(**status)


@router.post("/walkforward", response_model=JobStatusResponse)
async def submit_walk_forward(request: WalkForwardRequest):
    """Submit walk-forward validation job."""
    param_ranges = {k: (v[0], v[1]) for k, v in request.param_ranges.items()}

    job_id = await scheduler.submit_walk_forward(
        strategy_id=request.strategy_id,
        param_ranges=param_ranges,
        train_size=request.train_size,
        test_size=request.test_size,
        step_size=request.step_size,
    )

    status = await scheduler.get_job_result(job_id)
    return JobStatusResponse(**status)


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str):
    """Get status of optimization job."""
    status = await scheduler.get_job_result(job_id)
    if not status:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobStatusResponse(**status)


@router.get("/", response_model=list[JobStatusResponse])
async def list_jobs(status_filter: Optional[str] = None):
    """List all optimization jobs."""
    jobs = await scheduler.get_all_jobs()
    if status_filter:
        jobs = [j for j in jobs if j["status"] == status_filter]
    return [JobStatusResponse(**j) for j in jobs if j]


@router.delete("/{job_id}")
async def cancel_job(job_id: str):
    """Cancel a running optimization job."""
    cancelled = await scheduler.cancel_job(job_id)
    if not cancelled:
        raise HTTPException(status_code=404, detail="Job not found or already completed")
    return {"message": "Job cancelled", "job_id": job_id}


@router.post("/cleanup")
async def cleanup_jobs(max_age_hours: int = 24):
    """Clean up completed jobs older than specified hours."""
    count = await scheduler.cleanup_completed_jobs(max_age_hours)
    return {"message": f"Cleaned up {count} jobs"}


@router.post("/batch")
async def submit_batch_optimization(request: GAOptimizationRequest, n_jobs: int = 4):
    """Submit batch of parallel optimization jobs."""
    param_ranges = {k: (v[0], v[1]) for k, v in request.param_ranges.items()}

    job_ids = await scheduler.submit_batch_optimization(
        strategy_id=request.strategy_id,
        param_ranges=param_ranges,
        n_jobs=n_jobs,
    )

    return {"job_ids": job_ids, "count": len(job_ids)}