"""Stripe Metered Billing Integration.

This module provides:
- Stripe customer and subscription management
- Usage-based billing with metered quantities
- Invoice generation and payment handling
- Webhook handling for Stripe events
"""

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional

import stripe
from stripe import stripe_object as stripe_obj


class BillingStatus(Enum):
    """Billing account status."""
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    TRIALING = "trialing"
    INCOMPLETE = "incomplete"


@dataclass
class StripeCustomer:
    """Stripe customer information."""
    customer_id: str
    email: str
    workspace_id: str
    plan: str = "free"
    status: BillingStatus = BillingStatus.ACTIVE
    current_period_start: Optional[datetime] = None
    current_period_end: Optional[datetime] = None
    subscription_id: Optional[str] = None
    stripe_customer: Optional[stripe.Customer] = None


@dataclass
class UsageRecord:
    """Stripe usage record for metered billing."""
    id: str
    subscription_item_id: str
    quantity: int
    timestamp: datetime
    action: str = "increment"


class StripeBillingService:
    """Stripe billing service for metered usage."""
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("STRIPE_API_KEY")
        if self.api_key:
            stripe.api_key = self.api_key
        
        self._customers: Dict[str, StripeCustomer] = {}
        self._price_map = self._init_price_map()
    
    def _init_price_map(self) -> Dict[str, str]:
        return {
            "backtest_run": os.getenv("STRIPE_PRICE_BACKTEST", "price_backtest123"),
            "optimization_run": os.getenv("STRIPE_PRICE_OPTIMIZATION", "price_optimization123"),
            "api_request": os.getenv("STRIPE_PRICE_API", "price_api123"),
            "storage_mb": os.getenv("STRIPE_PRICE_STORAGE", "price_storage123"),
            "replay_minute": os.getenv("STRIPE_PRICE_REPLAY", "price_replay123"),
            "strategy_execution": os.getenv("STRIPE_PRICE_STRATEGY", "price_strategy123"),
        }
    
    async def create_customer(
        self,
        email: str,
        workspace_id: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> StripeCustomer:
        """Create a Stripe customer."""
        if not self.api_key:
            return StripeCustomer(
                customer_id="demo",
                email=email,
                workspace_id=workspace_id,
            )
        
        try:
            customer = stripe.Customer.create(
                email=email,
                metadata={
                    "workspace_id": workspace_id,
                    **(metadata or {}),
                },
            )
            
            stripe_customer = StripeCustomer(
                customer_id=customer.id,
                email=email,
                workspace_id=workspace_id,
                stripe_customer=customer,
            )
            
            self._customers[workspace_id] = stripe_customer
            return stripe_customer
            
        except stripe.error.StripeError as e:
            raise RuntimeError(f"Failed to create customer: {str(e)}")
    
    async def create_subscription(
        self,
        workspace_id: str,
        plan_name: str,
    ) -> StripeCustomer:
        """Create a subscription for a customer."""
        if workspace_id not in self._customers:
            raise ValueError(f"Customer not found for workspace: {workspace_id}")
        
        customer = self._customers[workspace_id]
        
        if not self.api_key:
            customer.plan = plan_name
            customer.status = BillingStatus.TRIALING
            return customer
        
        price_id = self._get_price_for_plan(plan_name)
        
        try:
            subscription = stripe.Subscription.create(
                customer=customer.customer_id,
                items=[{"price": price_id}],
                metadata={"workspace_id": workspace_id},
            )
            
            customer.subscription_id = subscription.id
            customer.plan = plan_name
            customer.status = BillingStatus(subscription.status)
            
            if subscription.current_period_start:
                customer.current_period_start = datetime.fromtimestamp(
                    subscription.current_period_start
                )
            if subscription.current_period_end:
                customer.current_period_end = datetime.fromtimestamp(
                    subscription.current_period_end
                )
            
            return customer
            
        except stripe.error.StripeError as e:
            raise RuntimeError(f"Failed to create subscription: {str(e)}")
    
    def _get_price_for_plan(self, plan_name: str) -> str:
        plan_prices = {
            "starter": os.getenv("STRIPE_PRICE_STARTER", "price_starter123"),
            "pro": os.getenv("STRIPE_PRICE_PRO", "price_pro123"),
            "enterprise": os.getenv("STRIPE_PRICE_ENTERPRISE", "price_enterprise123"),
        }
        return plan_prices.get(plan_name, "price_free")
    
    async def update_subscription(
        self,
        workspace_id: str,
        new_plan: str,
    ) -> StripeCustomer:
        """Update a subscription to a new plan."""
        if workspace_id not in self._customers:
            raise ValueError(f"Customer not found for workspace: {workspace_id}")
        
        customer = self._customers[workspace_id]
        
        if not self.api_key:
            customer.plan = new_plan
            return customer
        
        if not customer.subscription_id:
            return await self.create_subscription(workspace_id, new_plan)
        
        try:
            subscription = stripe.Subscription.retrieve(customer.subscription_id)
            
            new_price_id = self._get_price_for_plan(new_plan)
            
            updated_subscription = stripe.Subscription.modify(
                customer.subscription_id,
                items=[{
                    "id": subscription.items.data[0].id,
                    "price": new_price_id,
                }],
            )
            
            customer.plan = new_plan
            customer.status = BillingStatus(updated_subscription.status)
            
            return customer
            
        except stripe.error.StripeError as e:
            raise RuntimeError(f"Failed to update subscription: {str(e)}")
    
    async def cancel_subscription(
        self,
        workspace_id: str,
        cancel_at_period_end: bool = True,
    ) -> bool:
        """Cancel a subscription."""
        if workspace_id not in self._customers:
            return False
        
        customer = self._customers[workspace_id]
        
        if not self.api_key:
            customer.status = BillingStatus.CANCELED
            return True
        
        if not customer.subscription_id:
            return False
        
        try:
            if cancel_at_period_end:
                stripe.Subscription.modify(
                    customer.subscription_id,
                    cancel_at_period_end=True,
                )
            else:
                stripe.Subscription.cancel(customer.subscription_id)
            
            customer.status = BillingStatus.CANCELED
            return True
            
        except stripe.error.StripeError:
            return False
    
    async def report_usage(
        self,
        workspace_id: str,
        usage_type: str,
        quantity: int,
        timestamp: Optional[datetime] = None,
    ) -> Optional[UsageRecord]:
        """Report usage for metered billing."""
        if not self.api_key:
            return UsageRecord(
                id="demo",
                subscription_item_id="demo",
                quantity=quantity,
                timestamp=timestamp or datetime.utcnow(),
            )
        
        customer = self._customers.get(workspace_id)
        if not customer or not customer.subscription_id:
            return None
        
        price_id = self._price_map.get(usage_type)
        if not price_id:
            return None
        
        try:
            subscription = stripe.Subscription.retrieve(customer.subscription_id)
            item_id = subscription.items.data[0].id
            
            usage_record = stripe.SubscriptionItem.create_usage_record(
                item_id,
                quantity=quantity,
                timestamp=int((timestamp or datetime.utcnow()).timestamp()),
                action="increment",
            )
            
            return UsageRecord(
                id=usage_record.id,
                subscription_item_id=item_id,
                quantity=quantity,
                timestamp=timestamp or datetime.utcnow(),
            )
            
        except stripe.error.StripeError:
            return None
    
    async def get_usage_summary(
        self,
        workspace_id: str,
    ) -> Dict[str, Any]:
        """Get usage summary from Stripe."""
        customer = self._customers.get(workspace_id)
        
        if not customer or not self.api_key:
            return {
                "backtest_runs": 0,
                "optimization_runs": 0,
                "api_requests": 0,
            }
        
        try:
            if not customer.subscription_id:
                return {}
            
            subscription = stripe.Subscription.retrieve(customer.subscription_id)
            
            usage_summaries = stripe.UsageRecordSummary.list(
                subscription_item_id=subscription.items.data[0].id,
                limit=10,
            )
            
            summary = {}
            for item in usage_summaries.data:
                summary[item.id] = {
                    "total_usage": item.total_usage,
                    "period_start": datetime.fromtimestamp(item.period.start).isoformat(),
                    "period_end": datetime.fromtimestamp(item.period.end).isoformat(),
                }
            
            return summary
            
        except stripe.error.StripeError:
            return {}
    
    async def create_checkout_session(
        self,
        workspace_id: str,
        price_id: str,
        success_url: str,
        cancel_url: str,
    ) -> Optional[str]:
        """Create a Stripe checkout session."""
        if not self.api_key:
            return "demo_checkout_session"
        
        customer = self._customers.get(workspace_id)
        if not customer:
            return None
        
        try:
            session = stripe.checkout.Session.create(
                customer=customer.customer_id,
                mode="subscription",
                line_items=[{"price": price_id, "quantity": 1}],
                success_url=success_url,
                cancel_url=cancel_url,
                metadata={"workspace_id": workspace_id},
            )
            
            return session.url
            
        except stripe.error.StripeError:
            return None
    
    async def create_portal_session(
        self,
        workspace_id: str,
        return_url: str,
    ) -> Optional[str]:
        """Create a Stripe customer portal session."""
        if not self.api_key:
            return "demo_portal_session"
        
        customer = self._customers.get(workspace_id)
        if not customer:
            return None
        
        try:
            session = stripe.billing_portal.Session.create(
                customer=customer.customer_id,
                return_url=return_url,
            )
            
            return session.url
            
        except stripe.error.StripeError:
            return None
    
    def get_customer(self, workspace_id: str) -> Optional[StripeCustomer]:
        """Get customer by workspace ID."""
        return self._customers.get(workspace_id)
    
    async def handle_webhook(
        self,
        payload: bytes,
        signature: str,
        webhook_secret: str,
    ) -> Dict[str, Any]:
        """Handle Stripe webhook events."""
        if not self.api_key:
            return {"status": "demo_mode"}
        
        try:
            event = stripe.Webhook.construct_event(
                payload, signature, webhook_secret
            )
        except ValueError:
            return {"status": "invalid_payload"}
        except stripe.error.SignatureVerificationError:
            return {"status": "invalid_signature"}
        
        event_type = event.get("type")
        
        if event_type == "customer.subscription.created":
            data = event.get("data", {}).get("object", {})
            workspace_id = data.get("metadata", {}).get("workspace_id")
            if workspace_id and workspace_id in self._customers:
                self._customers[workspace_id].status = BillingStatus.ACTIVE
        
        elif event_type == "customer.subscription.updated":
            data = event.get("data", {}).get("object", {})
            workspace_id = data.get("metadata", {}).get("workspace_id")
            if workspace_id and workspace_id in self._customers:
                self._customers[workspace_id].status = BillingStatus(
                    data.get("status", "active")
                )
        
        elif event_type == "customer.subscription.deleted":
            data = event.get("data", {}).get("object", {})
            workspace_id = data.get("metadata", {}).get("workspace_id")
            if workspace_id and workspace_id in self._customers:
                self._customers[workspace_id].status = BillingStatus.CANCELED
        
        elif event_type == "invoice.payment_succeeded":
            data = event.get("data", {}).get("object", {})
            customer_id = data.get("customer")
            for customer in self._customers.values():
                if customer.customer_id == customer_id:
                    customer.current_period_start = datetime.utcnow()
                    customer.current_period_end = datetime.utcnow() + timedelta(days=30)
        
        return {"status": "processed", "event_type": event_type}


class BillingManager:
    """Manages billing operations across the platform."""
    
    def __init__(
        self,
        stripe_service: StripeBillingService,
        usage_tracker: Any,
    ):
        self.stripe = stripe_service
        self.usage = usage_tracker
    
    async def sync_usage_to_stripe(
        self,
        workspace_id: str,
    ) -> Dict[str, Any]:
        """Sync current usage to Stripe for metered billing."""
        current = await self.usage.get_current_usage(workspace_id)
        
        results = {
            "backtest_runs": await self.stripe.report_usage(
                workspace_id, "backtest_run", current.backtest_runs
            ),
            "optimization_runs": await self.stripe.report_usage(
                workspace_id, "optimization_run", current.optimization_runs
            ),
            "api_requests": await self.stripe.report_usage(
                workspace_id, "api_request", current.api_requests
            ),
            "replay_minutes": await self.stripe.report_usage(
                workspace_id, "replay_minute", int(current.replay_minutes)
            ),
            "strategy_executions": await self.stripe.report_usage(
                workspace_id, "strategy_execution", current.strategy_executions
            ),
        }
        
        return results
    
    async def check_billing_status(
        self,
        workspace_id: str,
    ) -> Dict[str, Any]:
        """Check billing status and usage."""
        customer = self.stripe.get_customer(workspace_id)
        
        if not customer:
            return {
                "status": "no_customer",
                "plan": "free",
                "usage": {},
            }
        
        usage = await self.usage.get_current_usage(workspace_id)
        plan_limits = await self.usage.check_plan_limits(workspace_id, customer.plan)
        
        return {
            "status": customer.status.value,
            "plan": customer.plan,
            "current_period_end": (
                customer.current_period_end.isoformat()
                if customer.current_period_end else None
            ),
            "usage": usage.to_dict(),
            "limits": plan_limits,
        }


_billing_service: Optional[StripeBillingService] = None


def get_stripe_billing_service() -> StripeBillingService:
    """Get global Stripe billing service."""
    global _billing_service
    if _billing_service is None:
        _billing_service = StripeBillingService()
    return _billing_service