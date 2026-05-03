"""Metered Usage Tracker - listens to EventBus for usage tracking.

This module provides:
- Real-time usage tracking for billable events
- Per-workspace and per-user metrics
- Usage aggregation and reporting
- Stripe integration for metered billing
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional
import logging

import redis.asyncio as redis

logger = logging.getLogger(__name__)


class UsageEventType(str, Enum):
    """Billable event types."""
    BACKTEST_RUN = "backtest_run"
    OPTIMIZATION_RUN = "optimization_run"
    API_REQUEST = "api_request"
    DATA_STORAGE = "data_storage"
    REPLAY_MINUTE = "replay_minute"
    STRATEGY_EXECUTION = "strategy_execution"
    WEBHOOK_REQUEST = "webhook_request"
    RL_TRAINING = "rl_training"
    ORDER_EXECUTION = "order_execution"


@dataclass
class UsageRecord:
    """Single usage record."""
    event_type: UsageEventType
    workspace_id: str
    user_id: str
    amount: float = 1.0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class UsageMetrics:
    """Aggregated usage metrics for a workspace."""
    workspace_id: str
    start_date: datetime
    end_date: datetime
    
    backtest_runs: int = 0
    optimization_runs: int = 0
    api_requests: int = 0
    data_storage_mb: float = 0
    replay_minutes: float = 0
    strategy_executions: int = 0
    webhook_requests: int = 0
    rl_trainings: int = 0
    order_executions: int = 0
    
    @property
    def total_cost(self) -> float:
        return (
            self.backtest_runs * 0.50 +
            self.optimization_runs * 2.00 +
            self.api_requests * 0.0001 +
            self.data_storage_mb * 0.10 +
            self.replay_minutes * 0.05 +
            self.strategy_executions * 0.10 +
            self.webhook_requests * 0.01 +
            self.rl_trainings * 5.00 +
            self.order_executions * 0.02
        )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "backtest_runs": self.backtest_runs,
            "optimization_runs": self.optimization_runs,
            "api_requests": self.api_requests,
            "data_storage_mb": self.data_storage_mb,
            "replay_minutes": self.replay_minutes,
            "strategy_executions": self.strategy_executions,
            "webhook_requests": self.webhook_requests,
            "rl_trainings": self.rl_trainings,
            "order_executions": self.order_executions,
            "total_cost": self.total_cost,
        }


@dataclass
class PlanLimits:
    """Plan limits for a workspace."""
    plan_name: str
    monthly_backtests: int = 100
    monthly_optimizations: int = 10
    daily_api_requests: int = 10000
    storage_mb: int = 1000
    monthly_replay_minutes: int = 1000
    monthly_strategy_executions: int = 5000
    monthly_webhooks: int = 1000
    monthly_rl_trainings: int = 5
    monthly_order_executions: int = 1000


PLANS = {
    "free": PlanLimits(
        plan_name="free",
        monthly_backtests=10,
        monthly_optimizations=1,
        daily_api_requests=100,
        storage_mb=100,
        monthly_replay_minutes=60,
        monthly_strategy_executions=100,
        monthly_webhooks=50,
        monthly_rl_trainings=0,
        monthly_order_executions=50,
    ),
    "starter": PlanLimits(
        plan_name="starter",
        monthly_backtests=100,
        monthly_optimizations=10,
        daily_api_requests=10000,
        storage_mb=1000,
        monthly_replay_minutes=1000,
        monthly_strategy_executions=5000,
        monthly_webhooks=1000,
        monthly_rl_trainings=2,
        monthly_order_executions=500,
    ),
    "pro": PlanLimits(
        plan_name="pro",
        monthly_backtests=500,
        monthly_optimizations=50,
        daily_api_requests=100000,
        storage_mb=10000,
        monthly_replay_minutes=10000,
        monthly_strategy_executions=50000,
        monthly_webhooks=10000,
        monthly_rl_trainings=10,
        monthly_order_executions=5000,
    ),
    "enterprise": PlanLimits(
        plan_name="enterprise",
        monthly_backtests=-1,  # Unlimited
        monthly_optimizations=-1,
        daily_api_requests=-1,
        storage_mb=-1,
        monthly_replay_minutes=-1,
        monthly_strategy_executions=-1,
        monthly_webhooks=-1,
        monthly_rl_trainings=-1,
        monthly_order_executions=-1,
    ),
}


class UsageTracker:
    """Tracks usage events and calculates metrics.
    
    Integrates with EventBus to track:
    - Backtest runs
    - Optimization jobs
    - API requests
    - Storage usage
    - Replay minutes
    - Strategy executions
    - Webhook calls
    - RL training sessions
    - Order executions
    """
    
    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self.redis_url = redis_url
        self._redis: Optional[redis.Redis] = None
        self._subscribers: Dict[str, int] = {}
    
    async def connect(self) -> None:
        """Connect to Redis."""
        self._redis = redis.from_url(
            self.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
    
    async def disconnect(self) -> None:
        """Disconnect from Redis."""
        if self._redis:
            await self._redis.close()
    
    async def track_usage(
        self,
        workspace_id: str,
        user_id: str,
        event_type: UsageEventType,
        amount: float = 1.0,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Track a usage event."""
        if not self._redis:
            return
        
        timestamp = datetime.utcnow()
        date_key = timestamp.strftime("%Y-%m-%d")
        hour_key = timestamp.strftime("%Y-%m-%d-%H")
        
        event_key = f"usage:{workspace_id}:{event_type.value}:{date_key}"
        hour_event_key = f"usage:{workspace_id}:{event_type.value}:{hour_key}"
        
        pipe = self._redis.pipeline()
        
        pipe.incrbyfloat(event_key, amount)
        pipe.incrbyfloat(hour_event_key, amount)
        pipe.expire(event_key, 60 * 60 * 90)
        pipe.expire(hour_event_key, 60 * 60 * 25)
        
        await pipe.execute()
        
        logger.info(
            f"Tracked usage: {workspace_id}/{event_type.value}={amount}"
        )
    
    async def get_usage(
        self,
        workspace_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> UsageMetrics:
        """Get aggregated usage for a date range."""
        metrics = UsageMetrics(
            workspace_id=workspace_id,
            start_date=start_date,
            end_date=end_date,
        )
        
        if not self._redis:
            return metrics
        
        current = start_date
        while current <= end_date:
            date_key = current.strftime("%Y-%m-%d")
            
            for event_type in UsageEventType:
                key = f"usage:{workspace_id}:{event_type.value}:{date_key}"
                value = await self._redis.get(key)
                
                if value:
                    amount = float(value)
                    self._add_to_metrics(metrics, event_type, amount)
            
            current += timedelta(days=1)
        
        return metrics
    
    def _add_to_metrics(
        self,
        metrics: UsageMetrics,
        event_type: UsageEventType,
        amount: float,
    ) -> None:
        """Add usage amount to metrics."""
        if event_type == UsageEventType.BACKTEST_RUN:
            metrics.backtest_runs += int(amount)
        elif event_type == UsageEventType.OPTIMIZATION_RUN:
            metrics.optimization_runs += int(amount)
        elif event_type == UsageEventType.API_REQUEST:
            metrics.api_requests += int(amount)
        elif event_type == UsageEventType.DATA_STORAGE:
            metrics.data_storage_mb += amount
        elif event_type == UsageEventType.REPLAY_MINUTE:
            metrics.replay_minutes += amount
        elif event_type == UsageEventType.STRATEGY_EXECUTION:
            metrics.strategy_executions += int(amount)
        elif event_type == UsageEventType.WEBHOOK_REQUEST:
            metrics.webhook_requests += int(amount)
        elif event_type == UsageEventType.RL_TRAINING:
            metrics.rl_trainings += int(amount)
        elif event_type == UsageEventType.ORDER_EXECUTION:
            metrics.order_executions += int(amount)
    
    async def get_current_usage(
        self,
        workspace_id: str,
    ) -> UsageMetrics:
        """Get current month's usage."""
        now = datetime.utcnow()
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        return await self.get_usage(workspace_id, start_of_month, now)
    
    async def check_plan_limits(
        self,
        workspace_id: str,
        plan_name: str,
    ) -> Dict[str, Any]:
        """Check if workspace is within plan limits."""
        plan = PLANS.get(plan_name, PLANS["free"])
        current = await self.get_current_usage(workspace_id)
        
        results = {
            "within_limits": True,
            "limits": {},
            "usage": {},
            "overages": {},
        }
        
        if plan.monthly_backtests > 0:
            used = current.backtest_runs
            limit = plan.monthly_backtests
            results["limits"]["backtest_runs"] = limit
            results["usage"]["backtest_runs"] = used
            if used >= limit:
                results["within_limits"] = False
                results["overages"]["backtest_runs"] = used - limit
        
        if plan.monthly_optimizations > 0:
            used = current.optimization_runs
            limit = plan.monthly_optimizations
            results["limits"]["optimization_runs"] = limit
            results["usage"]["optimization_runs"] = used
            if used >= limit:
                results["within_limits"] = False
                results["overages"]["optimization_runs"] = used - limit
        
        if plan.daily_api_requests > 0:
            used = current.api_requests
            limit = plan.daily_api_requests
            results["limits"]["daily_api_requests"] = limit
            results["usage"]["api_requests"] = used
        
        if plan.monthly_replay_minutes > 0:
            used = current.replay_minutes
            limit = plan.monthly_replay_minutes
            results["limits"]["replay_minutes"] = limit
            results["usage"]["replay_minutes"] = used
            if used >= limit:
                results["within_limits"] = False
                results["overages"]["replay_minutes"] = used - limit
        
        if plan.monthly_strategy_executions > 0:
            used = current.strategy_executions
            limit = plan.monthly_strategy_executions
            results["limits"]["strategy_executions"] = limit
            results["usage"]["strategy_executions"] = used
            if used >= limit:
                results["within_limits"] = False
                results["overages"]["strategy_executions"] = used - limit
        
        return results
    
    async def get_usage_by_hour(
        self,
        workspace_id: str,
        event_type: UsageEventType,
        hours: int = 24,
    ) -> List[Dict[str, Any]]:
        """Get hourly usage breakdown."""
        results = []
        
        if not self._redis:
            return results
        
        now = datetime.utcnow()
        
        for i in range(hours):
            hour = now - timedelta(hours=i)
            hour_key = hour.strftime("%Y-%m-%d-%H")
            
            key = f"usage:{workspace_id}:{event_type.value}:{hour_key}"
            value = await self._redis.get(key)
            
            results.append({
                "hour": hour_key,
                "value": float(value) if value else 0,
            })
        
        return list(reversed(results))
    
    async def reset_usage(self, workspace_id: str) -> None:
        """Reset all usage for a workspace."""
        if not self._redis:
            return
        
        keys = []
        async for key in self._redis.scan_iter(f"usage:{workspace_id}:*"):
            keys.append(key)
        
        if keys:
            await self._redis.delete(*keys)
        
        logger.info(f"Reset usage for workspace: {workspace_id}")


class EventBusUsageListener:
    """Listens to EventBus and forwards events to UsageTracker."""
    
    def __init__(self, tracker: UsageTracker):
        self.tracker = tracker
        self._running = False
    
    async def start(self) -> None:
        """Start listening to events."""
        from app.events.event_bus import event_bus, EventType, Event
        
        async def handle_backtest(event: Event):
            if event.workspace_id:
                await self.tracker.track_usage(
                    workspace_id=str(event.workspace_id),
                    user_id=event.data.get("user_id", "unknown"),
                    event_type=UsageEventType.BACKTEST_RUN,
                    metadata=event.data,
                )
        
        async def handle_optimization(event: Event):
            if event.workspace_id:
                await self.tracker.track_usage(
                    workspace_id=str(event.workspace_id),
                    user_id=event.data.get("user_id", "unknown"),
                    event_type=UsageEventType.OPTIMIZATION_RUN,
                    metadata=event.data,
                )
        
        async def handle_strategy(event: Event):
            if event.workspace_id:
                await self.tracker.track_usage(
                    workspace_id=str(event.workspace_id),
                    user_id=event.data.get("user_id", "unknown"),
                    event_type=UsageEventType.STRATEGY_EXECUTION,
                    metadata=event.data,
                )
        
        async def handle_webhook(event: Event):
            if event.workspace_id:
                await self.tracker.track_usage(
                    workspace_id=str(event.workspace_id),
                    user_id=event.data.get("user_id", "unknown"),
                    event_type=UsageEventType.WEBHOOK_REQUEST,
                    metadata=event.data,
                )
        
        async def handle_order(event: Event):
            if event.workspace_id:
                await self.tracker.track_usage(
                    workspace_id=str(event.workspace_id),
                    user_id=event.data.get("user_id", "unknown"),
                    event_type=UsageEventType.ORDER_EXECUTION,
                    metadata=event.data,
                )
        
        event_bus.subscribe(EventType.BACKTEST_COMPLETE, handle_backtest)
        event_bus.subscribe(EventType.OPTIMIZATION_COMPLETE, handle_optimization)
        event_bus.subscribe(EventType.SIGNAL, handle_strategy)
        event_bus.subscribe(EventType.TRADE, handle_order)
        
        self._running = True
    
    async def stop(self) -> None:
        """Stop listening to events."""
        self._running = False


_usage_tracker: Optional[UsageTracker] = None


def get_usage_tracker() -> UsageTracker:
    """Get global usage tracker instance."""
    global _usage_tracker
    if _usage_tracker is None:
        _usage_tracker = UsageTracker()
    return _usage_tracker