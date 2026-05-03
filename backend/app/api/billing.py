"""API endpoints for SaaS Billing and User Dashboard.

This module provides:
- Usage tracking and reporting
- Plan management (free/starter/pro/enterprise)
- Stripe subscription management
- API key management
"""

from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db, get_current_user
from ...core.billing import (
    UsageTracker,
    get_usage_tracker,
    StripeBillingService,
    get_stripe_billing_service,
    BillingManager,
    PLANS,
    UsageMetrics,
)


router = APIRouter(prefix="/api/v1/billing", tags=["Billing"])


class UsageResponse(BaseModel):
    """Response for usage metrics."""
    workspace_id: str
    backtest_runs: int
    optimization_runs: int
    api_requests: int
    data_storage_mb: float
    replay_minutes: float
    strategy_executions: int
    webhook_requests: int
    rl_trainings: int
    order_executions: int
    total_cost: float
    period_start: str
    period_end: str


class PlanInfo(BaseModel):
    """Plan information."""
    name: str
    monthly_backtests: int
    monthly_optimizations: int
    daily_api_requests: int
    storage_mb: int
    monthly_replay_minutes: int
    monthly_strategy_executions: int
    monthly_webhooks: int
    monthly_rl_trainings: int
    monthly_order_executions: int


class PlanListResponse(BaseModel):
    """Response with available plans."""
    plans: List[PlanInfo]


class CurrentPlanResponse(BaseModel):
    """Response for current plan info."""
    plan: str
    status: str
    current_period_end: Optional[str]
    within_limits: bool
    usage: Dict[str, int]
    limits: Dict[str, int]
    overages: Dict[str, int]


class SubscriptionRequest(BaseModel):
    """Request to update subscription."""
    plan: str = Field(..., pattern="^(starter|pro|enterprise)$")


class SubscriptionResponse(BaseModel):
    """Response for subscription update."""
    status: str
    plan: str
    checkout_url: Optional[str] = None


class UsageByHourResponse(BaseModel):
    """Response for hourly usage."""
    event_type: str
    data: List[Dict[str, Any]]


class APIKeyCreateRequest(BaseModel):
    """Request to create an API key."""
    name: str
    permissions: List[str] = Field(default_factory=lambda: ["read"])


class APIKeyResponse(BaseModel):
    """Response for API key."""
    id: str
    name: str
    key_prefix: str
    permissions: List[str]
    created_at: str
    last_used: Optional[str] = None


class APIKeyListResponse(BaseModel):
    """Response for API key list."""
    keys: List[APIKeyResponse]


class BillingStatusResponse(BaseModel):
    """Response for billing status."""
    status: str
    plan: str
    current_period_end: Optional[str]
    usage: Dict[str, Any]
    limits: Dict[str, Any]


class UsageSyncResponse(BaseModel):
    """Response for usage sync to Stripe."""
    status: str
    synced: Dict[str, Any]


_usage_trackers: Dict[str, UsageTracker] = {}
_billing_managers: Dict[str, BillingManager] = {}
_api_keys: Dict[str, List[Dict[str, Any]]] = {}


def get_usage_tracker() -> UsageTracker:
    """Get usage tracker."""
    return get_usage_tracker()


def get_billing_manager() -> BillingManager:
    """Get billing manager."""
    global _billing_managers
    
    if "default" not in _billing_managers:
        stripe_service = get_stripe_billing_service()
        usage_tracker = get_usage_tracker()
        _billing_managers["default"] = BillingManager(stripe_service, usage_tracker)
    
    return _billing_managers["default"]


@router.get("/plans", response_model=PlanListResponse)
async def list_plans():
    """List available subscription plans."""
    plans = [
        PlanInfo(
            name=name,
            monthly_backtests=plan.monthly_backtests,
            monthly_optimizations=plan.monthly_optimizations,
            daily_api_requests=plan.daily_api_requests,
            storage_mb=plan.storage_mb,
            monthly_replay_minutes=plan.monthly_replay_minutes,
            monthly_strategy_executions=plan.monthly_strategy_executions,
            monthly_webhooks=plan.monthly_webhooks,
            monthly_rl_trainings=plan.monthly_rl_trainings,
            monthly_order_executions=plan.monthly_order_executions,
        )
        for name, plan in PLANS.items()
    ]
    
    return PlanListResponse(plans=plans)


@router.get("/usage", response_model=UsageResponse)
async def get_usage(
    workspace_id: str = "default",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Get usage metrics for workspace."""
    tracker = get_usage_tracker()
    
    if start_date and end_date:
        start = datetime.fromisoformat(start_date)
        end = datetime.fromisoformat(end_date)
    else:
        now = datetime.utcnow()
        start = now.replace(day=1, hour=0, minute=0, second=0)
        end = now
    
    metrics = await tracker.get_usage(workspace_id, start, end)
    
    return UsageResponse(
        workspace_id=metrics.workspace_id,
        backtest_runs=metrics.backtest_runs,
        optimization_runs=metrics.optimization_runs,
        api_requests=metrics.api_requests,
        data_storage_mb=metrics.data_storage_mb,
        replay_minutes=metrics.replay_minutes,
        strategy_executions=metrics.strategy_executions,
        webhook_requests=metrics.webhook_requests,
        rl_trainings=metrics.rl_trainings,
        order_executions=metrics.order_executions,
        total_cost=metrics.total_cost,
        period_start=metrics.start_date.isoformat(),
        period_end=metrics.end_date.isoformat(),
    )


@router.get("/usage/hourly", response_model=UsageByHourResponse)
async def get_hourly_usage(
    event_type: str,
    hours: int = 24,
    workspace_id: str = "default",
):
    """Get hourly usage breakdown."""
    tracker = get_usage_tracker()
    
    from core.billing.usage_tracker import UsageEventType
    usage_type = UsageEventType(event_type)
    
    data = await tracker.get_usage_by_hour(workspace_id, usage_type, hours)
    
    return UsageByHourResponse(
        event_type=event_type,
        data=data,
    )


@router.get("/current-plan", response_model=CurrentPlanResponse)
async def get_current_plan(
    workspace_id: str = "default",
):
    """Get current plan and usage status."""
    manager = get_billing_manager()
    
    status = await manager.check_billing_status(workspace_id)
    
    return CurrentPlanResponse(
        plan=status.get("plan", "free"),
        status=status.get("status", "active"),
        current_period_end=status.get("current_period_end"),
        within_limits=status.get("limits", {}).get("within_limits", True),
        usage=status.get("usage", {}),
        limits=status.get("limits", {}).get("limits", {}),
        overages=status.get("limits", {}).get("overages", {}),
    )


@router.post("/subscribe", response_model=SubscriptionResponse)
async def subscribe(
    request: SubscriptionRequest,
    workspace_id: str = "default",
):
    """Subscribe to a plan."""
    stripe_service = get_stripe_billing_service()
    
    await stripe_service.create_subscription(workspace_id, request.plan)
    
    checkout_url = await stripe_service.create_checkout_session(
        workspace_id=workspace_id,
        price_id=f"price_{request.plan}",
        success_url="https://app.example.com/billing/success",
        cancel_url="https://app.example.com/billing/cancel",
    )
    
    return SubscriptionResponse(
        status="active",
        plan=request.plan,
        checkout_url=checkout_url,
    )


@router.post("/update-plan", response_model=SubscriptionResponse)
async def update_plan(
    request: SubscriptionRequest,
    workspace_id: str = "default",
):
    """Update subscription plan."""
    stripe_service = get_stripe_billing_service()
    
    customer = await stripe_service.update_subscription(workspace_id, request.plan)
    
    return SubscriptionResponse(
        status=customer.status.value,
        plan=customer.plan,
    )


@router.post("/cancel-subscription")
async def cancel_subscription(
    workspace_id: str = "default",
    cancel_at_period_end: bool = True,
):
    """Cancel subscription."""
    stripe_service = get_stripe_billing_service()
    
    success = await stripe_service.cancel_subscription(workspace_id, cancel_at_period_end)
    
    if not success:
        raise HTTPException(status_code=400, detail="Failed to cancel subscription")
    
    return {"status": "canceled", "cancels_at_period_end": cancel_at_period_end}


@router.get("/portal")
async def get_billing_portal(
    return_url: str = "https://app.example.com/billing",
    workspace_id: str = "default",
):
    """Get Stripe billing portal URL."""
    stripe_service = get_stripe_billing_service()
    
    portal_url = await stripe_service.create_portal_session(workspace_id, return_url)
    
    if not portal_url:
        raise HTTPException(status_code=400, detail="Failed to create portal session")
    
    return {"portal_url": portal_url}


@router.post("/sync-usage", response_model=UsageSyncResponse)
async def sync_usage_to_stripe(
    workspace_id: str = "default",
):
    """Sync usage to Stripe for metered billing."""
    manager = get_billing_manager()
    
    results = await manager.sync_usage_to_stripe(workspace_id)
    
    return UsageSyncResponse(
        status="synced",
        synced=results,
    )


@router.get("/status", response_model=BillingStatusResponse)
async def get_billing_status(
    workspace_id: str = "default",
):
    """Get overall billing status."""
    manager = get_billing_manager()
    
    status = await manager.check_billing_status(workspace_id)
    
    return BillingStatusResponse(
        status=status.get("status", "active"),
        plan=status.get("plan", "free"),
        current_period_end=status.get("current_period_end"),
        usage=status.get("usage", {}),
        limits=status.get("limits", {}).get("limits", {}),
    )


@router.post("/api-keys", response_model=APIKeyResponse)
async def create_api_key(
    request: APIKeyCreateRequest,
    workspace_id: str = "default",
):
    """Create a new API key."""
    key_id = str(uuid4())
    key_value = f"tk_{uuid4().hex}{uuid4().hex}"
    key_prefix = key_value[:12] + "..."
    
    if workspace_id not in _api_keys:
        _api_keys[workspace_id] = []
    
    api_key = {
        "id": key_id,
        "name": request.name,
        "key": key_value,
        "key_prefix": key_prefix,
        "permissions": request.permissions,
        "created_at": datetime.utcnow().isoformat(),
        "last_used": None,
    }
    
    _api_keys[workspace_id].append(api_key)
    
    return APIKeyResponse(
        id=api_key["id"],
        name=api_key["name"],
        key_prefix=api_key["key_prefix"],
        permissions=api_key["permissions"],
        created_at=api_key["created_at"],
        last_used=api_key["last_used"],
    )


@router.get("/api-keys", response_model=APIKeyListResponse)
async def list_api_keys(
    workspace_id: str = "default",
):
    """List all API keys for workspace."""
    keys = _api_keys.get(workspace_id, [])
    
    return APIKeyListResponse(
        keys=[
            APIKeyResponse(
                id=k["id"],
                name=k["name"],
                key_prefix=k["key_prefix"],
                permissions=k["permissions"],
                created_at=k["created_at"],
                last_used=k["last_used"],
            )
            for k in keys
        ]
    )


@router.delete("/api-keys/{key_id}")
async def delete_api_key(
    key_id: str,
    workspace_id: str = "default",
):
    """Delete an API key."""
    keys = _api_keys.get(workspace_id, [])
    
    for i, key in enumerate(keys):
        if key["id"] == key_id:
            del keys[i]
            return {"status": "deleted", "key_id": key_id}
    
    raise HTTPException(status_code=404, detail="API key not found")


@router.post("/api-keys/{key_id}/rotate")
async def rotate_api_key(
    key_id: str,
    workspace_id: str = "default",
):
    """Rotate an API key."""
    keys = _api_keys.get(workspace_id, [])
    
    for key in keys:
        if key["id"] == key_id:
            new_key_value = f"tk_{uuid4().hex}{uuid4().hex}"
            key["key"] = new_key_value
            key["key_prefix"] = new_key_value[:12] + "..."
            key["created_at"] = datetime.utcnow().isoformat()
            
            return {
                "status": "rotated",
                "key_id": key_id,
                "new_key_prefix": key["key_prefix"],
            }
    
    raise HTTPException(status_code=404, detail="API key not found")


@router.post("/usage/track")
async def track_usage(
    event_type: str,
    amount: float = 1.0,
    workspace_id: str = "default",
    user_id: str = "default",
):
    """Manually track a usage event."""
    from core.billing.usage_tracker import UsageEventType
    
    tracker = get_usage_tracker()
    
    try:
        usage_event = UsageEventType(event_type)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid event type")
    
    await tracker.track_usage(
        workspace_id=workspace_id,
        user_id=user_id,
        event_type=usage_event,
        amount=amount,
    )
    
    return {"status": "tracked", "event_type": event_type, "amount": amount}