"""Celery configuration and app setup."""

from celery import Celery
from pydantic_settings import BaseSettings


class CelerySettings(BaseSettings):
    redis_url: str = "redis://localhost:6379/0"
    task_serializer: str = "json"
    result_serializer: str = "json"
    accept_content: list[str] = ["json"]
    timezone: str = "UTC"
    enable_utc: bool = True
    task_track_started: bool = True
    task_time_limit: int = 3600
    task_soft_time_limit: int = 3000
    worker_prefetch_multiplier: int = 1
    worker_concurrency: int = 4


settings = CelerySettings()

celery_app = Celery(
    "trading_engine",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "core.optimization.tasks",
    ],
)

celery_app.config_from_object(settings)